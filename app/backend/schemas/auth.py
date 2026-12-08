from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SessionCreateRequest(BaseModel):
    ponto: int | str = Field(..., description="Número do ponto (apenas dígitos)")
    nome: str | None = Field(None, description="Campo de compatibilidade com clientes antigos")
    password: str | None = Field(
        None,
        max_length=128,
        description="Senha exigida na intranet quando o IP não está cadastrado para o usuário",
    )

    @field_validator("ponto", mode="before")
    @classmethod
    def normalize_ponto(cls, v: int | str) -> int:
        if isinstance(v, int):
            return v
        digits = "".join(c for c in str(v) if c.isdigit())
        if not digits:
            raise ValueError("Ponto inválido")
        return int(digits)


class SessionUserResponse(BaseModel):
    ponto: int
    nome: str
    ip: str
    auth_mode: str = "local"
    setor: str | None = None
    fornecedor: bool = False
    # False quando o IP atual difere do IP da sessão (modo local) — o SPA
    # reautentica o terminal sem perder a tela.
    ip_matches: bool = True


class PasswordLoginRequest(BaseModel):
    login: str = Field(..., min_length=1, description="E-mail ou número do ponto")
    password: str = Field(..., min_length=1)


class ActivateAccountRequest(BaseModel):
    token: str = Field(..., min_length=10)
    password: str = Field(..., min_length=8, max_length=128)


class PasswordEmailLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ponto: int = Field(..., strict=True, gt=0, le=2_147_483_647)


class ForgotPasswordRequest(PasswordEmailLookupRequest):
    confirmation: str = Field(..., pattern=r"^\d{1,12}\.[0-9a-f]{64}$")


class PasswordTokenCheckRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=128)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10)
    password: str = Field(..., min_length=8, max_length=128)


class SessionCreateResponse(BaseModel):
    status: str = "ok"
    message: str = "Sessão criada"
    user: SessionUserResponse


class SessionLogoutResponse(BaseModel):
    status: str = "ok"
    message: str = "Sessão encerrada"
