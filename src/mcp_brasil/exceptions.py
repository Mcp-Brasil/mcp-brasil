"""Exceções do projeto mcp-brasil."""


class McpBrasilError(Exception):
    """Exceção base para todas as exceções do mcp-brasil."""


class FeatureError(McpBrasilError):
    """Erro relacionado a uma feature (discovery, validação, etc.)."""


class HttpClientError(McpBrasilError):
    """Erro de comunicação HTTP com API externa.

    ``status_code`` traz o status HTTP quando a fonte chegou a responder
    (4xx/5xx). Fica ``None`` em falha de conexão, timeout ou JSON inválido.
    Serve para distinguir "a fonte disse que não existe" (404) de "a fonte
    falhou" sem depender do texto da mensagem.
    """

    def __init__(self, message: str = "", *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class AuthError(McpBrasilError):
    """Credencial ausente ou inválida para acessar API protegida."""
