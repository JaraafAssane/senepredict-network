"""Erreur métier portable : la couche API la convertit en réponse HTTP."""
class AppError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail); self.status, self.detail = status, detail
