import asyncio
from datetime import datetime, timezone, date, timedelta
from bson import ObjectId
from pymongo import ReturnDocument
from fastapi import HTTPException
from app.database import get_db
from app.models.common import serialize_doc


SEMANAS_POR_MES = 4


def esperado_mes(weekly_frequency: int) -> int:
    """Treinos esperados no mês inteiro: 4 semanas fixas (3x/sem → 12)."""
    return weekly_frequency * SEMANAS_POR_MES


def esperado_ate(weekly_frequency: int, dias_corridos: int) -> int:
    """Treinos esperados até agora, pelo ritmo — nunca passa do total do mês.
    É a base do percentual, pra ninguém ficar no vermelho no começo do mês."""
    return min(round(dias_corridos / 7 * weekly_frequency), esperado_mes(weekly_frequency))


def teto_ate(weekly_frequency: int, dias_corridos: int) -> int:
    """Máximo que o plano cobre até agora: a frequência cheia de cada semana já
    iniciada. Passou disso, o aluno está vindo mais do que o plano prevê."""
    semanas = -(-dias_corridos // 7)  # arredonda pra cima
    return min(weekly_frequency * semanas, esperado_mes(weekly_frequency))


async def mark_attendance(student_id: str, mark_date: date) -> dict:
    db = get_db()
    if not ObjectId.is_valid(student_id):
        raise HTTPException(status_code=404, detail="Aluno não encontrado")

    mark_dt = datetime.combine(mark_date, datetime.min.time())
    # upsert em paralelo com a checagem do aluno = o tempo de uma ida ao banco
    # (eram três em sequência). Já marcado → devolve o registro
    # original, sem mexer no horário em que foi marcado.
    student, doc = await asyncio.gather(
        db.students.find_one({"_id": ObjectId(student_id)}, {"_id": 1}),
        db.attendances.find_one_and_update(
            {"student_id": ObjectId(student_id), "date": mark_dt},
            {"$setOnInsert": {"created_at": datetime.now(timezone.utc)}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        ),
    )
    if not student:
        # aluno apagado nesse meio-tempo: não deixa presença órfã
        await db.attendances.delete_one({"_id": doc["_id"]})
        raise HTTPException(status_code=404, detail="Aluno não encontrado")
    return serialize_doc(doc)


async def unmark_attendance(student_id: str, mark_date: date):
    db = get_db()
    mark_dt = datetime.combine(mark_date, datetime.min.time())
    result = await db.attendances.delete_one({
        "student_id": ObjectId(student_id),
        "date": mark_dt,
    })
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Presença não encontrada")


async def get_today_list(day: date | None = None) -> list:
    db = get_db()
    # o servidor roda em UTC: depois das 21h de Brasília o "hoje" dele já é amanhã,
    # e a presença marcada à noite sumia da lista. Por isso vale o dia do aparelho.
    today = day or date.today()
    today_dt = datetime.combine(today, datetime.min.time())

    # em paralelo: cada ida ao banco custa caro daqui
    students, attendances = await asyncio.gather(
        db.students.find({"status": "active"}).sort("name", 1).to_list(length=500),
        db.attendances.find({"date": today_dt}, {"student_id": 1}).to_list(length=2000),
    )
    if not students:
        return []

    marked_set = {str(a["student_id"]) for a in attendances}

    result = []
    for s in students:
        doc = serialize_doc(s)
        doc["marked"] = str(s["_id"]) in marked_set

        if s.get("birthday"):
            b = s["birthday"]
            doc["birthday_today"] = (b.month == today.month and b.day == today.day)
        else:
            doc["birthday_today"] = False

        result.append(doc)
    return result


async def get_attendance_stats(student_id: str, year: int, month: int) -> dict:
    db = get_db()
    import calendar
    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    today = date.today()
    if last_day > today:
        last_day = today

    start_dt = datetime.combine(first_day, datetime.min.time())
    end_dt = datetime.combine(last_day, datetime.min.time())
    student, attended = await asyncio.gather(
        db.students.find_one({"_id": ObjectId(student_id)}, {"weekly_frequency": 1}),
        db.attendances.count_documents({
            "student_id": ObjectId(student_id),
            "date": {"$gte": start_dt, "$lte": end_dt},
        }),
    )
    if not student:
        raise HTTPException(status_code=404, detail="Aluno não encontrado")

    days_in_period = (last_day - first_day).days + 1
    weekly_frequency = student.get("weekly_frequency", 3)
    expected = esperado_mes(weekly_frequency)
    expected_so_far = esperado_ate(weekly_frequency, days_in_period)

    # taxa = sobre o total do mês, o mesmo número do "4/12" da tela.
    # faltas seguem o ritmo até hoje, pra não cobrar treino de dia que ainda não chegou.
    faltas = max(0, expected_so_far - attended)
    rate = round(attended / expected * 100, 1) if expected > 0 else 0.0

    return {
        "expected": expected,
        "expected_so_far": expected_so_far,
        "allowed_so_far": teto_ate(weekly_frequency, days_in_period),
        "attended": attended,
        "faltas": faltas,
        "rate": rate,
    }


async def get_month_attendance_list(year: int, month: int) -> list:
    import calendar as cal
    db = get_db()

    first_day = date(year, month, 1)
    last_day = date(year, month, cal.monthrange(year, month)[1])
    first_dt = datetime.combine(first_day, datetime.min.time())
    last_dt = datetime.combine(last_day, datetime.max.time())
    today = date.today()
    cutoff = min(last_day, today)

    students, att_docs = await asyncio.gather(
        db.students.find(
            {"status": "active"},
            {"_id": 1, "name": 1, "weekly_frequency": 1},
        ).sort("name", 1).to_list(500),
        db.attendances.find(
            {"date": {"$gte": first_dt, "$lte": last_dt}},
            {"student_id": 1, "date": 1},
        ).to_list(10000),
    )
    if not students:
        return []

    att_map: dict = {}
    for a in att_docs:
        sid = a["student_id"]
        d = a["date"]
        ds = d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
        att_map.setdefault(sid, set()).add(ds)

    days_in_period = (cutoff - first_day).days + 1

    result = []
    for s in students:
        weekly_frequency = s.get("weekly_frequency", 3)
        expected = esperado_mes(weekly_frequency)
        expected_so_far = esperado_ate(weekly_frequency, days_in_period)
        attended_set = att_map.get(s["_id"], set())
        attended = len(attended_set)
        result.append({
            "id": str(s["_id"]),
            "name": s.get("name", ""),
            "weekly_frequency": weekly_frequency,
            "attended": attended,
            "expected": expected,
            "expected_so_far": expected_so_far,
            "allowed_so_far": teto_ate(weekly_frequency, days_in_period),
        })
    return result


async def get_student_attendances_month(student_id: str, year: int, month: int) -> list:
    db = get_db()
    import calendar
    first_day = datetime(year, month, 1)
    last_day = datetime(year, month, calendar.monthrange(year, month)[1], 23, 59, 59)

    docs = await db.attendances.find({
        "student_id": ObjectId(student_id),
        "date": {"$gte": first_day, "$lte": last_day},
    }).sort("date", 1).to_list(length=100)
    return [serialize_doc(d) for d in docs]


# ── Alunos faltando ──────────────────────────────────────────────────────
DIAS_SUMIDO = 7          # dias corridos sem presença pra virar "sumido"
JANELA_QUEDA = 14        # compara os últimos 14 dias com os 14 anteriores
QUEDA_MIN_ANTES = 4      # só vale pra quem vinha de verdade
QUEDA_FATOR = 0.5        # caiu pela metade ou mais
QUEDA_MIN_DIAS_AULA = 3  # janela com menos dias de aula que isso não dá pra comparar
SONECA_AVISO = 7         # depois de avisado, some da lista por 7 dias


async def get_alunos_faltando(today: date | None = None) -> dict:
    """Quem o personal deveria procurar: sumidos, quem caiu muito e quem nunca veio.

    Dia de aula = dia em que alguém teve presença. Feriado, fim de semana e dia
    sem lançamento ficam fora da conta, senão todo mundo "cai" junto.
    """
    db = get_db()
    today = today or date.today()
    today_dt = datetime.combine(today, datetime.min.time())
    rec_ini = today_dt - timedelta(days=JANELA_QUEDA - 1)
    ant_ini = rec_ini - timedelta(days=JANELA_QUEDA)

    # as duas janelas olham a turma inteira, pra saber quais dias tiveram aula
    students, ultimas_docs, recentes = await asyncio.gather(
        db.students.find(
            {"status": "active"},
            {"_id": 1, "name": 1, "phone": 1, "created_at": 1, "aviso_falta_em": 1},
        ).sort("name", 1).to_list(length=500),
        db.attendances.aggregate([
            {"$group": {"_id": "$student_id", "ultima": {"$max": "$date"}}},
        ]).to_list(length=5000),
        db.attendances.find(
            {"date": {"$gte": ant_ini, "$lte": today_dt}},
            {"student_id": 1, "date": 1},
        ).to_list(length=20000),
    )
    if not students:
        return {"sumidos": [], "queda": [], "nunca_vieram": []}
    ultimas = {d["_id"]: d["ultima"] for d in ultimas_docs}
    dias_rec, dias_ant = set(), set()
    cont_rec: dict = {}
    cont_ant: dict = {}
    for a in recentes:
        if a["date"] >= rec_ini:
            dias_rec.add(a["date"])
            cont_rec[a["student_id"]] = cont_rec.get(a["student_id"], 0) + 1
        else:
            dias_ant.add(a["date"])
            cont_ant[a["student_id"]] = cont_ant.get(a["student_id"], 0) + 1
    comparavel = len(dias_rec) >= QUEDA_MIN_DIAS_AULA and len(dias_ant) >= QUEDA_MIN_DIAS_AULA

    limite_soneca = datetime.now(timezone.utc) - timedelta(days=SONECA_AVISO)
    sumidos, queda, nunca = [], [], []
    for s in students:
        avisado = s.get("aviso_falta_em")
        if avisado:
            if avisado.tzinfo is None:
                avisado = avisado.replace(tzinfo=timezone.utc)
            if avisado > limite_soneca:
                continue

        sid = s["_id"]
        base = {"id": str(sid), "name": s.get("name", ""), "phone": s.get("phone")}
        ultima = ultimas.get(sid)

        if ultima is None:
            criado = s.get("created_at")
            dias_cadastro = (today - criado.date()).days if criado else DIAS_SUMIDO
            # recém-cadastrado ainda não teve chance de vir
            if dias_cadastro >= DIAS_SUMIDO:
                nunca.append({**base, "dias_cadastro": dias_cadastro})
            continue

        dias_sem_vir = (today_dt - ultima).days
        info = {**base, "dias_sem_vir": dias_sem_vir, "ultima_presenca": ultima.strftime("%Y-%m-%d")}
        if dias_sem_vir >= DIAS_SUMIDO:
            sumidos.append(info)
            continue

        antes, depois = cont_ant.get(sid, 0), cont_rec.get(sid, 0)
        if comparavel and antes >= QUEDA_MIN_ANTES:
            ritmo_antes = antes / len(dias_ant)
            ritmo_depois = depois / len(dias_rec)
            if ritmo_depois <= ritmo_antes * QUEDA_FATOR:
                queda.append({**info, "antes": antes, "depois": depois})

    sumidos.sort(key=lambda x: -x["dias_sem_vir"])
    queda.sort(key=lambda x: x["depois"] - x["antes"])
    nunca.sort(key=lambda x: -x["dias_cadastro"])
    return {"sumidos": sumidos, "queda": queda, "nunca_vieram": nunca}


async def registrar_aviso_falta(student_id: str) -> dict:
    """Marca que o personal já procurou o aluno — ele sai da lista por uns dias."""
    db = get_db()
    result = await db.students.update_one(
        {"_id": ObjectId(student_id)},
        {"$set": {"aviso_falta_em": datetime.now(timezone.utc)}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Aluno não encontrado")
    return {"detail": "Aviso registrado"}
