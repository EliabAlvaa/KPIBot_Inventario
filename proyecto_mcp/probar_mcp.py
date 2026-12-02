"""Prueba el servidor MCP con un cliente MCP real (descubre e invoca herramientas).

Pasos (modo demo, sin Supabase):
  1) python crear_bd.py
  2) MODO_DEMO=1 python servidor_mcp.py        (en otra terminal)
  3) python probar_mcp.py

En Windows PowerShell:  $env:MODO_DEMO="1"; python servidor_mcp.py
"""
import asyncio
import json
import os
import sqlite3
import sys

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

load_dotenv()
MCP_URL = os.getenv("MCP_URL", "http://127.0.0.1:8001/mcp")
DB_PATH = os.getenv("INVENTARIO_DB", "inventario.db")
ESPERADAS = {"get_my_plan", "listar_productos", "productos_bajo_stock"}

resultados = []


def check(nombre: str, ok: bool, detalle: str = ""):
    resultados.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {nombre}" + (f"  -> {detalle}" if detalle else ""))


def sql(consulta: str, params: tuple = ()):
    con = sqlite3.connect(DB_PATH)
    try:
        return con.execute(consulta, params).fetchall()
    finally:
        con.close()


async def llamar(token: str | None, herramienta: str, args: dict | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token else None
    async with streamablehttp_client(MCP_URL, headers=headers) as (r, w, _):
        async with ClientSession(r, w) as sesion:
            await sesion.initialize()
            res = await sesion.call_tool(herramienta, args or {})
            texto = "".join(c.text for c in res.content if getattr(c, "type", "") == "text")
            return res.isError, texto


async def main():
    # 1) Descubrimiento de herramientas
    async with streamablehttp_client(MCP_URL) as (r, w, _):
        async with ClientSession(r, w) as sesion:
            await sesion.initialize()
            nombres = {t.name for t in (await sesion.list_tools()).tools}
    check("El cliente descubre las herramientas", ESPERADAS <= nombres, ", ".join(sorted(nombres)))

    # 2) Datos de la Base 2 comparados contra SQLite
    err, txt = await llamar("demo-tienda1", "listar_productos")
    datos = json.loads(txt)
    esperado = sql("SELECT COUNT(*) FROM productos WHERE tienda_id = 1")[0][0]
    check("listar_productos devuelve los productos de la tienda 1",
          not err and datos["total"] == esperado, f"{datos['total']} productos")
    check("Aislamiento: el usuario de la tienda 1 solo ve su tienda",
          {p["tienda_id"] for p in datos["productos"]} == {1})

    err, txt = await llamar("demo-tienda1", "listar_productos", {"categoria": "Bebidas"})
    datos = json.loads(txt)
    esperado = sql("SELECT COUNT(*) FROM productos WHERE tienda_id = 1 AND categoria = 'Bebidas'")[0][0]
    check("listar_productos filtra por categoría", not err and datos["total"] == esperado)

    err, txt = await llamar("demo-tienda1", "productos_bajo_stock")
    datos = json.loads(txt)
    esperado = sql("SELECT COUNT(*) FROM productos WHERE tienda_id = 1 AND stock < stock_minimo")[0][0]
    check("productos_bajo_stock coincide con la base", not err and datos["total"] == esperado,
          f"{datos['total']} productos en riesgo")

    # 3) Base 1 (plan) y roles
    err, txt = await llamar("demo-tienda1", "get_my_plan")
    check("get_my_plan: usuario gratuito", not err and json.loads(txt)["plan"] == "free")
    err, txt = await llamar("demo-premium2", "get_my_plan")
    check("get_my_plan: usuario premium", not err and json.loads(txt)["plan"] == "premium")

    err, txt = await llamar("demo-admin", "listar_productos")
    total_todas = sql("SELECT COUNT(*) FROM productos")[0][0]
    check("El admin ve los productos de todas las tiendas",
          not err and json.loads(txt)["total"] == total_todas, f"{total_todas} productos")

    # 4) Casos de error
    err, txt = await llamar(None, "listar_productos")
    check("Sin token: error NO_SESSION", err and "NO_SESSION" in txt)
    err, txt = await llamar("token-falso", "get_my_plan")
    check("Token inválido: error NO_SESSION", err and "NO_SESSION" in txt)
    err, txt = await llamar("demo-tienda1", "listar_productos", {"categoria": "x" * 80})
    check("Entrada inválida: error INVALID_INPUT", err and "INVALID_INPUT" in txt)

    ok = sum(resultados)
    print(f"\nResultado: {ok}/{len(resultados)} pruebas correctas")
    sys.exit(0 if ok == len(resultados) else 1)


if __name__ == "__main__":
    asyncio.run(main())
