class AgrimError(Exception):
    """Base error for capacity, wallet, and redemption operations."""


class NotFoundError(AgrimError):
    """The merchant, corporate, employee, or tranche does not exist."""


class ConflictError(AgrimError):
    """A unique record already exists, or an idempotency key was reused for a different request."""


class MerchantHoldError(AgrimError):
    """The merchant's risk status blocks this operation."""


class InsufficientCapacityError(AgrimError):
    """Unallocated merchant capacity cannot cover the requested wallet grant."""


class NothingToRedeemError(AgrimError):
    """The employee has no live credit, or the merchant has no capacity open right now."""


class UnbalancedEntryError(AgrimError):
    """Journal postings do not sum to zero for every unit."""
