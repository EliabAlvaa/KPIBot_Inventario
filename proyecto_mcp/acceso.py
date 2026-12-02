"""Autenticación, roles y acceso a la Base 1 (Supabase Postgres).

Toda la autorización se hace aquí, en el servidor. El usuario siempre sale del
token de sesión, nunca de un dato que mande el chatbot.
"""
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
MODO_DEMO = os.getenv("MODO_DEMO", "0") == "1"

# Usuarios de prueba, SOLO cuando MODO_DEMO=1 (pruebas locales sin Supabase).
USUARIOS_DEMO = {
    "demo-tienda1": {"id": "demo-1", "nombre": "Ana (Tienda 1)", "rol": "usuario",
                     "tienda_id": 1, "plan": "free", "estado": "active", "vigente_hasta": None},
    "demo-premium2": {"id": "demo-2", "nombre": "Luis (Tienda 2)", "rol": "usuario",
                      "tienda_id": 2, "plan": "premium", "estado": "active", "vigente_hasta": None},
    "demo-admin": {"id": "demo-0", "nombre": "Admin", "rol": "admin",
                   "tienda_id": None, "plan": "premium", "estado": "active", "vigente_hasta": None},
}


class ErrorAcceso(Exception):
    """Error de autenticación o autorización con un código estable."""

    def __init__(self, code: str, mensaje: str):
        super().__init__(f"{code}: {mensaje}")
        self.code = code
        self.mensaje = mensaje


def _headers_servicio() -> dict:
    return {
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }


def _rest_get(tabla: str, params: dict) -> list:
    r = httpx.get(f"{SUPABASE_URL}/rest/v1/{tabla}", params=params,
                  headers=_headers_servicio(), timeout=10)
    r.raise_for_status()
    return r.json()


def obtener_usuario(token: str) -> dict:
    """Valida el token y devuelve id, nombre, rol, tienda_id y plan del usuario."""
    if not token:
        raise ErrorAcceso("NO_SESSION", "Falta el token de sesión.")
    if MODO_DEMO and token in USUARIOS_DEMO:
        return dict(USUARIOS_DEMO[token])
    if not SUPABASE_URL:
        raise ErrorAcceso("NO_SESSION", "Sesión inválida.")
    try:
        r = httpx.get(f"{SUPABASE_URL}/auth/v1/user",
                      headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {token}"},
                      timeout=10)
    except httpx.HTTPError:
        raise ErrorAcceso("INTERNAL", "No se pudo validar la sesión.")
    if r.status_code != 200:
        raise ErrorAcceso("NO_SESSION", "Token inválido o vencido.")
    uid = r.json()["id"]
    try:
        perfil = _rest_get("profiles", {"id": f"eq.{uid}", "select": "id,nombre,rol,tienda_id"})
        sub = _rest_get("subscriptions", {"user_id": f"eq.{uid}",
                                          "select": "plan,estado,vigente_hasta"})
    except httpx.HTTPError:
        raise ErrorAcceso("INTERNAL", "No se pudo consultar la cuenta.")
    if not perfil:
        raise ErrorAcceso("FORBIDDEN", "La cuenta no tiene perfil.")
    usuario = dict(perfil[0])
    s = sub[0] if sub else {}
    activo = s.get("plan") == "premium" and s.get("estado") in ("active", "trialing")
    usuario.update({"plan": "premium" if activo else "free",
                    "estado": s.get("estado", "active"),
                    "vigente_hasta": s.get("vigente_hasta")})
    return usuario


def actualizar_suscripcion(user_id: str, plan: str, estado: str,
                           customer_id: str | None = None, subscription_id: str | None = None):
    """Crea o actualiza la suscripción de un usuario (la llama el webhook de Stripe)."""
    datos = {"user_id": user_id, "plan": plan, "estado": estado}
    if customer_id:
        datos["stripe_customer_id"] = customer_id
    if subscription_id:
        datos["stripe_subscription_id"] = subscription_id
    h = _headers_servicio()
    h["Prefer"] = "resolution=merge-duplicates"
    r = httpx.post(f"{SUPABASE_URL}/rest/v1/subscriptions?on_conflict=user_id",
                   json=datos, headers=h, timeout=10)
    r.raise_for_status()


def actualizar_por_suscripcion_stripe(subscription_id: str, plan: str, estado: str):
    """Cambia el plan usando el id de suscripción de Stripe (cancelación o pago fallido)."""
    r = httpx.patch(f"{SUPABASE_URL}/rest/v1/subscriptions",
                    params={"stripe_subscription_id": f"eq.{subscription_id}"},
                    json={"plan": plan, "estado": estado}, headers=_headers_servicio(), timeout=10)
    r.raise_for_status()
