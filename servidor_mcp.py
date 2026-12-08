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

@mcp.tool()
def buscar_producto(ctx: Context, nombre: str) -> dict:
    """Busca un producto por su nombre (búsqueda parcial) y devuelve su stock, precio y categoría."""
    u = _usuario(ctx)
    if not nombre or len(nombre) > 50:
        raise ValueError("INVALID_INPUT: el nombre debe tener entre 1 y 50 caracteres.")
    
    donde, params = _alcance(u)
    sql = f"SELECT id, tienda_id, nombre, categoria, precio, stock, stock_minimo FROM productos WHERE {donde} AND nombre LIKE ?"
    params = params + (f"%{nombre}%",)
    
    filas = _consulta(sql + " ORDER BY nombre", params)
    return {"total": len(filas), "productos": filas}


@mcp.tool()
def comparar_periodos(ctx: Context, dias: int = 7) -> dict:
    """[PREMIUM] Compara las ventas de los últimos 'dias' contra el periodo anterior de la misma duración."""
    u = _usuario(ctx)
    if u["plan"] != "premium":
        raise ValueError("FORBIDDEN: Esta herramienta requiere el plan premium.")
    if dias < 1 or dias > 90:
        raise ValueError("INVALID_INPUT: los días deben estar entre 1 y 90.")
    
    donde, params = _alcance(u)
    
    sql = f"""
        SELECT 
            SUM(CASE WHEN fecha >= date('now', '-{dias} days') THEN total ELSE 0 END) as actual,
            SUM(CASE WHEN fecha < date('now', '-{dias} days') AND fecha >= date('now', '-{dias*2} days') THEN total ELSE 0 END) as anterior
        FROM ventas 
        WHERE {donde}
    """
    
    resultado = _consulta(sql, params)[0]
    actual = resultado["actual"] or 0.0
    anterior = resultado["anterior"] or 0.0
    
    diferencia = actual - anterior
    porcentaje = (diferencia / anterior * 100) if anterior > 0 else 0.0
    
    return {
        "dias_comparados": dias,
        "ventas_actuales": round(actual, 2),
        "ventas_anteriores": round(anterior, 2),
        "diferencia": round(diferencia, 2),
        "porcentaje_cambio": round(porcentaje, 2)
    }


@mcp.tool()
def reporte_inventario(ctx: Context) -> dict:
    """[PREMIUM] Genera un reporte general del inventario: valor total, productos agotados y categorías con más stock."""
    u = _usuario(ctx)
    if u["plan"] != "premium":
        raise ValueError("FORBIDDEN: Esta herramienta requiere el plan premium.")
    
    donde, params = _alcance(u)
    
    valor_total = _consulta(f"SELECT SUM(precio * stock) as total FROM productos WHERE {donde}", params)[0]["total"] or 0.0
    agotados = _consulta(f"SELECT nombre FROM productos WHERE {donde} AND stock = 0", params)
    categorias = _consulta(f"SELECT categoria, SUM(stock) as total_stock FROM productos WHERE {donde} GROUP BY categoria ORDER BY total_stock DESC LIMIT 3", params)
    
    return {
        "valor_total_inventario": round(valor_total, 2),
        "productos_agotados": [p["nombre"] for p in agotados],
        "top_categorias_stock": categorias
    }

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
