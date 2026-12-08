"""Crea inventario.db (Base 2) con datos ficticios y reproducibles.

Uso:  python crear_bd.py
Siempre genera los mismos datos (semilla fija), igual que el ejemplo de la materia.
"""
import os
import random
import sqlite3
from datetime import date, timedelta

DB_PATH = os.getenv("INVENTARIO_DB", "inventario.db")
FECHA_BASE = date(2026, 11, 30)  # fecha fija para que los datos sean reproducibles

PRODUCTOS = [
    ("Refresco cola 600 ml", "Bebidas", 18.0),
    ("Agua natural 1 L", "Bebidas", 12.0),
    ("Jugo de naranja 500 ml", "Bebidas", 22.0),
    ("Papas fritas 45 g", "Botanas", 17.0),
    ("Galletas de avena", "Botanas", 15.0),
    ("Cacahuates salados", "Botanas", 14.0),
    ("Leche entera 1 L", "Lácteos", 27.0),
    ("Yogurt natural 1 kg", "Lácteos", 45.0),
    ("Queso fresco 250 g", "Lácteos", 52.0),
    ("Pan de caja", "Panadería", 38.0),
    ("Bolillo (pieza)", "Panadería", 3.5),
    ("Detergente 1 kg", "Limpieza", 48.0),
    ("Jabón de barra", "Limpieza", 14.0),
    ("Papel higiénico 4 rollos", "Limpieza", 36.0),
]
TIENDAS = [1, 2, 3]


def crear():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    rnd = random.Random(2026)
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.executescript(
        """
        CREATE TABLE productos (
            id INTEGER PRIMARY KEY,
            tienda_id INTEGER NOT NULL,
            nombre TEXT NOT NULL,
            categoria TEXT NOT NULL,
            precio REAL NOT NULL,
            stock INTEGER NOT NULL,
            stock_minimo INTEGER NOT NULL
        );
        CREATE TABLE ventas (
            id INTEGER PRIMARY KEY,
            tienda_id INTEGER NOT NULL,
            producto_id INTEGER NOT NULL REFERENCES productos(id),
            fecha TEXT NOT NULL,
            cantidad INTEGER NOT NULL,
            total REAL NOT NULL
        );
        CREATE INDEX idx_productos_tienda ON productos(tienda_id);
        CREATE INDEX idx_ventas_tienda_fecha ON ventas(tienda_id, fecha);
        """
    )
    for tienda in TIENDAS:
        for nombre, categoria, precio in PRODUCTOS:
            minimo = rnd.randint(8, 20)
            # algunos productos quedan por debajo del mínimo a propósito
            stock = rnd.randint(0, minimo - 1) if rnd.random() < 0.3 else rnd.randint(minimo, minimo + 60)
            cur.execute(
                "INSERT INTO productos (tienda_id, nombre, categoria, precio, stock, stock_minimo) VALUES (?,?,?,?,?,?)",
                (tienda, nombre, categoria, precio, stock, minimo),
            )
    cur.execute("SELECT id, tienda_id, precio FROM productos")
    for pid, tienda, precio in cur.fetchall():
        for dias in range(0, 56):  # ocho semanas de ventas
            if rnd.random() < 0.55:
                cantidad = rnd.randint(1, 9)
                fecha = (FECHA_BASE - timedelta(days=dias)).isoformat()
                cur.execute(
                    "INSERT INTO ventas (tienda_id, producto_id, fecha, cantidad, total) VALUES (?,?,?,?,?)",
                    (tienda, pid, fecha, cantidad, round(cantidad * precio, 2)),
                )
    con.commit()
    n_prod = cur.execute("SELECT COUNT(*) FROM productos").fetchone()[0]
    n_ven = cur.execute("SELECT COUNT(*) FROM ventas").fetchone()[0]
    con.close()
    print(f"{DB_PATH} creada: {n_prod} productos y {n_ven} ventas en {len(TIENDAS)} tiendas.")


if __name__ == "__main__":
    crear()
