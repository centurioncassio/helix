"""Simulated login (threats T9): the role comes from this registry, never from the client."""

from types import MappingProxyType

from helix.domain.audit import Role, User

DEMO_USERS = MappingProxyType(
    {
        u.id: u
        for u in (
            User(id="u-analyst-1", name="Ana Analista", role=Role.ANALYST),
            User(id="u-analyst-2", name="Bruno Analista", role=Role.ANALYST),
            User(id="u-manager", name="Gil Gestor", role=Role.MANAGER),
        )
    }
)


def find_user(user_id: str) -> User | None:
    return DEMO_USERS.get(user_id)
