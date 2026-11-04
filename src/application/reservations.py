from datetime import UTC, datetime

from src.application.ports import ReservationMaintenancePort


class ReservationLifecycleService:
    def __init__(self, maintenance: ReservationMaintenancePort, clock=lambda: datetime.now(UTC)):
        self.maintenance = maintenance
        self.clock = clock

    def expire_due(self) -> int:
        return self.maintenance.expire_pending(self.clock())
