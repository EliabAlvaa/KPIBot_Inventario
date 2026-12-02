"""Servidor MCP de KPIBot Inventario (FastMCP, transporte Streamable HTTP).

Herramientas de solo lectura:
  - get_my_plan          (Base 1: Supabase)
  - listar_productos     (Base 2: SQLite)
  - productos_bajo_stock (Base 2: SQLite)

El usuario y su tienda salen del token de sesión (cabecera Authorization),
nunca de un dato que mande el chatbot.
"""
import os
import sqlite3

from dotenv import load_dotenv
from mcp.server.fastmcp import Context, FastMCP

from acceso import ErrorAcceso, obtener_usuario

load_dotenv()

DB_PATH = os.getenv("INVENTARIO_DB", "inventario.db")

mcp = FastMCP(
    "kpibot-inventario",
    instructions="Consulta el inventario de la tienda del usuario autenticado. Solo lectura.",
    host=os.getenv("MCP_HOST", "127.0.0.1"),
    port=int(os.getenv("MCP_PORT", "8001")),
)


def _token(ctx: Context) -> str:
    try:
        auth = ctx.request_context.request.headers.get("authorization", "")
    except Exception:
        auth = ""
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def _usuario(ctx: Context) -> dict:
    try:
        return obtener_usuario(_token(ctx))
    except ErrorAcceso as e:
        raise ValueError(f"{e.code}: {e.mensaje}")


def _consulta(sql: str, params: tuple = ()) -> list[dict]:
    """Consulta parametrizada en modo solo lectura sobre inventario.db."""
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(f) for f in con.execute(sql, params).fetchall()]
    except sqlite3.Error:
        raise ValueError("INTERNAL: no se pudo consultar el inventario.")
    finally:
        con.close()


def _alcance(usuario: dict) -> tuple[str, tuple]:
    """Filtro por tienda: el usuario ve solo su tienda; el admin ve todas."""
    if usuario["rol"] == "admin":
        return "1=1", ()
    if usuario.get("tienda_id") is None:
        raise ValueError("FORBIDDEN: la cuenta no tiene tienda asignada.")
    return "tienda_id = ?", (usuario["tienda_id"],)


@mcp.tool()
def get_my_plan(ctx: Context) -> dict:
    """Devuelve el plan (free o premium), el estado y el rol de la cuenta del usuario autenticado."""
    u = _usuario(ctx)
    return {"nombre": u["nombre"], "rol": u["rol"], "plan": u["plan"],
            "estado": u["estado"], "vigente_hasta": u["vigente_hasta"]}


@mcp.tool()
def listar_productos(ctx: Context, categoria: str | None = None) -> dict:
    """Lista los productos de la tienda del usuario con precio y stock.
    Opcionalmente filtra por categoría (por ejemplo Bebidas, Botanas, Lácteos, Panadería, Limpieza)."""
    u = _usuario(ctx)
    donde, params = _alcance(u)
    sql = f"SELECT id, tienda_id, nombre, categoria, precio, stock, stock_minimo FROM productos WHERE {donde}"
    if categoria is not None:
        categoria = categoria.strip()
        if not categoria or len(categoria) > 40:
            raise ValueError("INVALID_INPUT: la categoría debe tener entre 1 y 40 caracteres.")
        sql += " AND categoria = ? COLLATE NOCASE"
        params = params + (categoria,)
    filas = _consulta(sql + " ORDER BY tienda_id, nombre", params)
    return {"total": len(filas), "productos": filas}


@mcp.tool()
def productos_bajo_stock(ctx: Context) -> dict:
    """Lista los productos cuyo stock está por debajo de su stock mínimo (necesitan reabastecerse)."""
    u = _usuario(ctx)
    donde, params = _alcance(u)
    filas = _consulta(
        "SELECT id, tienda_id, nombre, categoria, stock, stock_minimo, "
        "(stock_minimo - stock) AS faltante FROM productos "
        f"WHERE {donde} AND stock < stock_minimo ORDER BY faltante DESC", params)
    return {"total": len(filas), "productos": filas}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
