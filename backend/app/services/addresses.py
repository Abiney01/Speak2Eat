"""Address service enforcing at most one default address per user."""

from app.db.account_repositories import AddressRecord, get_address_repository


async def list_addresses(user_id: int) -> list[AddressRecord]:
    """Return all addresses belonging to user_id."""
    repo = get_address_repository()
    return await repo.list_by_user(user_id)


async def create_address(
    user_id: int,
    *,
    label: str,
    line1: str,
    line2: str | None,
    city: str,
    pincode: str,
    is_default: bool,
) -> AddressRecord:
    """Create an address for user_id, clearing any previous default if is_default=True."""
    repo = get_address_repository()
    if is_default:
        await repo.clear_default(user_id)
    return await repo.create(
        user_id,
        label=label,
        line1=line1,
        line2=line2,
        city=city,
        pincode=pincode,
        is_default=is_default,
    )


async def update_address(
    address_id: int,
    user_id: int,
    *,
    updates: dict[str, object],
) -> AddressRecord | None:
    """Update an address owned by user_id, enforcing at most one default."""
    repo = get_address_repository()
    existing = await repo.get_by_id(address_id, user_id)
    if existing is None:
        return None
    if updates.get("is_default") is True:
        await repo.clear_default(user_id)
    return await repo.update(address_id, user_id, updates=updates)


async def delete_address(address_id: int, user_id: int) -> bool:
    """Delete an address owned by user_id."""
    repo = get_address_repository()
    return await repo.delete(address_id, user_id)
