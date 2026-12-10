class PagoError(Exception):
    """A payment operation failed. `codigo` is a stable code safe to show to apps; `detalle` is for logs only."""

    def __init__(self, codigo: str, detalle: str = ""):
        super().__init__(codigo)
        self.codigo, self.detalle = codigo, detalle


class PagoRechazado(PagoError):
    """The card was declined or the request was refused by the processor."""


class PagosNoDisponibles(PagoError):
    """The processor is not configured or could not be reached. Nothing is known to have happened."""


class TarjetaError(PagoError):
    """A saved-card rule was broken (limit reached, duplicate, not yours). `codigo` is safe to show to apps."""
