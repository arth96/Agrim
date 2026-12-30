import hmac
import uuid
from datetime import datetime
from typing import Callable, Iterator, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine

from agrim.config import Settings
from agrim.db import init_db, make_engine, session_factory
from agrim.errors import (
    AgrimError,
    ConflictError,
    InsufficientCapacityError,
    MerchantHoldError,
    NotFoundError,
    NothingToRedeemError,
)
from agrim.models import utcnow
from agrim.schemas import (
    CorporateIn,
    CorporateOut,
    CoverageOut,
    EmployeeIn,
    EmployeeOut,
    ExpiryOut,
    GrantIn,
    GrantOut,
    MerchantIn,
    MerchantOut,
    MerchantSignals,
    RedemptionIn,
    RedemptionOut,
    TrancheIn,
    TrancheOut,
    WalletOut,
)
from agrim.service import CapacityService

_STATUS_BY_ERROR = {
    NotFoundError: 404,
    ConflictError: 409,
    InsufficientCapacityError: 409,
    MerchantHoldError: 423,
    NothingToRedeemError: 422,
}


def create_app(
    settings: Optional[Settings] = None,
    engine: Optional[Engine] = None,
    clock: Callable[[], datetime] = utcnow,
) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = engine or make_engine(settings.database_url)
    init_db(engine)
    factory = session_factory(engine)

    def require_admin(authorization: Optional[str] = Header(default=None)) -> None:
        if not settings.admin_token:
            return
        expected = f"Bearer {settings.admin_token}"
        if authorization is None or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail="invalid admin token")

    def get_service() -> Iterator[CapacityService]:
        with factory() as session:
            yield CapacityService(session, clock=clock)

    app = FastAPI(title="Agrim", version="0.1.0", dependencies=[Depends(require_admin)])

    @app.exception_handler(AgrimError)
    def _domain_error(_request: Request, exc: AgrimError) -> JSONResponse:
        status = next((code for cls, code in _STATUS_BY_ERROR.items() if isinstance(exc, cls)), 400)
        return JSONResponse(status_code=status, content={"error": type(exc).__name__, "detail": str(exc)})

    @app.post("/merchants", response_model=MerchantOut, status_code=201)
    def onboard_merchant(data: MerchantIn, service: CapacityService = Depends(get_service)):
        return service.onboard_merchant(data)

    @app.post("/merchants/{merchant_id}/tranches", response_model=TrancheOut, status_code=201)
    def advance(
        merchant_id: uuid.UUID,
        data: TrancheIn,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200),
        service: CapacityService = Depends(get_service),
    ):
        return service.advance(merchant_id, data, idempotency_key)

    @app.post("/merchants/{merchant_id}/signals", response_model=MerchantOut)
    def apply_signals(
        merchant_id: uuid.UUID, data: MerchantSignals, service: CapacityService = Depends(get_service)
    ):
        return service.apply_signals(merchant_id, data)

    @app.post("/merchants/{merchant_id}/reinstate", response_model=MerchantOut)
    def reinstate(merchant_id: uuid.UUID, service: CapacityService = Depends(get_service)):
        return service.reinstate(merchant_id)

    @app.post("/corporates", response_model=CorporateOut, status_code=201)
    def add_corporate(data: CorporateIn, service: CapacityService = Depends(get_service)):
        return service.add_corporate(data)

    @app.post("/employees", response_model=EmployeeOut, status_code=201)
    def add_employee(data: EmployeeIn, service: CapacityService = Depends(get_service)):
        return service.add_employee(data)

    @app.post("/employees/{employee_id}/grants", response_model=GrantOut, status_code=201)
    def fund_wallet(
        employee_id: uuid.UUID,
        data: GrantIn,
        idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200),
        service: CapacityService = Depends(get_service),
    ):
        return service.fund_wallet(employee_id, data, idempotency_key)

    @app.get("/employees/{employee_id}/wallet", response_model=WalletOut)
    def wallet(employee_id: uuid.UUID, service: CapacityService = Depends(get_service)):
        return WalletOut(employee_id=employee_id, balance=service.wallet_balance(employee_id))

    @app.post("/redemptions", response_model=RedemptionOut)
    def redeem(data: RedemptionIn, service: CapacityService = Depends(get_service)):
        return service.redeem(data)

    @app.post("/jobs/expire", response_model=ExpiryOut)
    def expire(service: CapacityService = Depends(get_service)):
        return ExpiryOut(
            grants_expired_face=service.expire_grants(),
            tranches_expired_face=service.expire_tranches(),
        )

    @app.get("/coverage", response_model=CoverageOut)
    def coverage(service: CapacityService = Depends(get_service)):
        return service.coverage()

    return app
