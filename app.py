import os
import secrets
from contextlib import contextmanager
from typing import Annotated

import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

app = FastAPI(title='API de vacaciones', version='1.0.0')

def authorize(authorization: Annotated[str | None, Header()] = None):
    key = os.getenv('API_KEY', '')
    if not key:
        raise HTTPException(503, 'Falta configurar API_KEY en el servidor')
    if not secrets.compare_digest(authorization or '', 'Bearer ' + key):
        raise HTTPException(401, 'No autorizado')

@contextmanager
def database():
    url = os.getenv('DATABASE_URL', '')
    if not url:
        raise HTTPException(503, 'Falta configurar DATABASE_URL en el servidor')
    try:
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=15, sslmode='require') as connection:
            yield connection
    except psycopg.Error:
        raise HTTPException(503, 'No fue posible completar la operación en la base de datos') from None

class Discount(BaseModel):
    dias: int = Field(gt=0, le=32767, strict=True)
    saldo_esperado: int = Field(ge=0, le=32767, strict=True)

@app.get('/health')
def health():
    return {'ok': True}

@app.get('/dias-libres', dependencies=[Depends(authorize)])
def get_days(email: Annotated[str, Query(min_length=3, max_length=254)]):
    with database() as connection:
        row = connection.execute(
            'SELECT id, email, vacation_days, sick_days FROM public.dias_libres WHERE email = %s LIMIT 1',
            (email.strip().lower(),),
        ).fetchone()
    # Same shape as Postgres Always Output Data; empty employee takes existing rejection branch.
    return row or {}

@app.post('/dias-libres/{employee_id}/descontar', dependencies=[Depends(authorize)])
def discount_days(employee_id: int, body: Discount):
    if employee_id <= 0:
        raise HTTPException(422, 'Identificador inválido')
    with database() as connection:
        row = connection.execute(
            '''UPDATE public.dias_libres
               SET vacation_days = vacation_days - %s
               WHERE id = %s AND vacation_days = %s AND vacation_days >= %s
               RETURNING id, email, vacation_days, sick_days''',
            (body.dias, employee_id, body.saldo_esperado, body.dias),
        ).fetchone()
        if row is None:
            raise HTTPException(409, 'Saldo insuficiente, saldo modificado o descuento ya aplicado; revisar antes de reintentar')
    return row
