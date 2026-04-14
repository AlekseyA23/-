from flask import Flask, render_template, request, jsonify
import sqlite3
import json
import os

app = Flask(__name__)
DB_NAME = "skat_bot.db"

# ---------- ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ ----------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    
    # Таблица протоколов (с несколькими линиями и альтернативами)
    cur.execute('''CREATE TABLE IF NOT EXISTS protocols (
        id INTEGER PRIMARY KEY,
        localization TEXT,
        risk_level TEXT,
        line1 TEXT,
        line2 TEXT,
        line3 TEXT,
        allergy_alt TEXT,
        renal_alt TEXT,
        note TEXT
    )''')
    
    # Таблица факторов риска
    cur.execute('''CREATE TABLE IF NOT EXISTS risk_factors (
        id INTEGER PRIMARY KEY,
        name TEXT UNIQUE
    )''')
    
    # Заполнение данными, если пусто
    cur.execute("SELECT COUNT(*) FROM protocols")
    if cur.fetchone()[0] == 0:
        protocols = [
            ("Пневмония", "community", "Амоксициллин/клавуланат", "Цефтриаксон+Азитромицин", "Левофлоксацин", "Макролиды", "Цефтриаксон 1г/сут при CrCl<30", "Внебольничная"),
            ("Пневмония", "early_nosocomial", "Цефтриаксон", "Левофлоксацин", "Моксифлоксацин", "Азитромицин+Цефтриаксон", "Цефтриаксон 1г/сут", "Ранняя нозокомиальная (<5 дней)"),
            ("Пневмония", "late_mrsa", "Линезолид+Цефепим", "Ванкомицин+Пиперациллин/тазобактам", "Тигециклин+Цефепим", "Линезолид", "Коррекция цефепима при CrCl<60", "Риск МРЗС"),
            ("Пневмония", "late_pseudomonas", "Пиперациллин/тазобактам", "Меропенем+Амикацин", "Цефепим+Амикацин", "Колистин+Меропенем", "Коррекция всех по CrCl", "Риск P. aeruginosa"),
            ("Интраабдоминальная", "community", "Цефтриаксон+Метронидазол", "Левофлоксацин+Метронидазол", "Моксифлоксацин", "Метронидазол+амоксициллин/клавуланат", "Метронидазол без коррекции", "Внебольничная"),
            ("Интраабдоминальная", "late_mrsa", "Ванкомицин+Пиперациллин/тазобактам", "Тигециклин", "Линезолид+Меропенем", "Даптомицин+Метронидазол", "Коррекция ванкомицина и пиперациллина", "Риск МРЗС"),
            ("Интраабдоминальная", "late_pseudomonas", "Меропенем", "Пиперациллин/тазобактам+Амикацин", "Цефепим+Метронидазол", "Колистин+Меропенем", "Коррекция по CrCl", "Риск P. aeruginosa"),
            ("ИМВП", "community", "Цефтриаксон", "Левофлоксацин", "Фосфомицин", "Нитрофурантоин", "Цефтриаксон 1г/сут", "Внебольничная"),
            ("ИМВП", "late_mrsa", "Ванкомицин", "Линезолид", "Даптомицин", "Рифампицин+котримоксазол", "Ванкомицин по CrCl", "Катетер-ассоциированная, риск МРЗС"),
            ("ИМВП", "late_pseudomonas", "Пиперациллин/тазобактам", "Цефепим", "Меропенем", "Амикацин", "Коррекция всех", "Риск P. aeruginosa"),
            ("Сепсис", "early_nosocomial", "Пиперациллин/тазобактам", "Цефтриаксон+Метронидазол", "Меропенем", "Ванкомицин+Цефтриаксон", "Коррекция по CrCl", "Ранний нозокомиальный"),
            ("Сепсис", "late_mrsa", "Ванкомицин+Пиперациллин/тазобактам", "Меропенем+Линезолид", "Цефепим+Линезолид+Метронидазол", "Даптомицин+Меропенем", "Коррекция всех", "Риск МРЗС"),
            ("Сепсис", "late_pseudomonas", "Меропенем+Амикацин", "Цефепим+Амикацин", "Пиперациллин/тазобактам+Тобрамицин", "Колистин+Меропенем", "Коррекция всех", "Риск P. aeruginosa"),
        ]
        cur.executemany("INSERT INTO protocols (localization, risk_level, line1, line2, line3, allergy_alt, renal_alt, note) VALUES (?,?,?,?,?,?,?,?)", protocols)
    
    cur.execute("SELECT COUNT(*) FROM risk_factors")
    if cur.fetchone()[0] == 0:
        factors = [
            "ИВЛ > 5 дней",
            "Предшествующие антибиотики (цефалоспорины/фторхинолоны)",
            "Колонизация/инфекция МРЗС в анамнезе",
            "Нейтропения (<500)",
            "Катетер центральной вены >7 дней",
            "Послеоперационная рана (абдоминальная)",
            "Длительная госпитализация (>14 дней)"
        ]
        for f in factors:
            cur.execute("INSERT INTO risk_factors (name) VALUES (?)", (f,))


conn.commit()
    conn.close()

# ---------- ФУНКЦИИ РАСЧЁТА ----------
def calculate_crcl(age, weight, creatinine, sex):
    if creatinine > 20:
        scr = creatinine / 88.4
    else:
        scr = creatinine
    crcl = (140 - age) * weight / (72 * scr)
    if sex == 'female':
        crcl *= 0.85
    return max(crcl, 5.0)

def determine_risk_level(hospital_days, risk_factors):
    if hospital_days < 2:
        return "community"
    elif hospital_days <= 7:
        return "early_nosocomial"
    else:
        has_mrsa = any(f in ["Предшествующие антибиотики (цефалоспорины/фторхинолоны)", "Колонизация/инфекция МРЗС в анамнезе", "Катетер центральной вены >7 дней"] for f in risk_factors)
        has_pseudomonas = any(f in ["ИВЛ > 5 дней", "Нейтропения (<500)", "Длительная госпитализация (>14 дней)"] for f in risk_factors)
        if has_mrsa:
            return "late_mrsa"
        elif has_pseudomonas:
            return "late_pseudomonas"
        else:
            return "early_nosocomial"

def interpret_lab(leukocytes, esr, pct):
    result = []
    if leukocytes == "<4.0":
        result.append("Лейкопения — возможна вирусная инфекция, сепсис.")
    elif leukocytes == "4.0-10.0":
        result.append("Лейкоциты в норме — не исключает бактериальную инфекцию.")
    elif leukocytes == "10.0-15.0":
        result.append("Умеренный лейкоцитоз — характерен для бактериальной инфекции.")
    elif leukocytes == ">15.0":
        result.append("Выраженный лейкоцитоз — высокая вероятность бактериальной инфекции.")
    if esr == "<10":
        result.append("СОЭ в норме — маловероятно активное воспаление.")
    elif esr == "10-30":
        result.append("СОЭ умеренно повышена.")
    elif esr == "30-60":
        result.append("СОЭ значительно повышена — характерно для бактериальных инфекций.")
    elif esr == ">60":
        result.append("СОЭ резко повышена — тяжелая инфекция, сепсис.")
    if pct == "<0.1":
        result.append("Прокальцитонин <0.1 — бактериальная инфекция маловероятна.")
    elif pct == "0.1-0.25":
        result.append("Прокальцитонин 0.1-0.25 — локальная инфекция возможна.")
    elif pct == "0.25-0.5":
        result.append("Прокальцитонин 0.25-0.5 — высокая вероятность бактериальной инфекции.")
    elif pct == ">0.5":
        result.append("Прокальцитонин >0.5 — бактериальная инфекция очень вероятна.")
    return result

def get_protocol(localization, risk_level):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT line1, line2, line3, allergy_alt, renal_alt, note FROM protocols WHERE localization=? AND risk_level=?", (localization, risk_level))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"line1": row[0], "line2": row[1], "line3": row[2], "allergy_alt": row[3], "renal_alt": row[4], "note": row[5]}
    return None

# ---------- FLASK РОУТЫ ----------
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/risk_factors', methods=['GET'])
def get_risk_factors():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT name FROM risk_factors")
    factors = [row[0] for row in cur.fetchall()]
    conn.close()
    return jsonify(factors)

@app.route('/api/recommend', methods=['POST'])
def recommend():
    data = request.json
    localization = data.get('localization')
    hospital_days = float(data.get('hospital_days', 1))
    risk_factors = data.get('risk_factors', [])
    age = int(data.get('age', 60))
    weight = float(data.get('weight', 70))
    creatinine = float(data.get('creatinine', 80))
    sex = data.get('sex', 'male')
    sofa = int(data.get('sofa', 0))
    leukocytes = data.get('leukocytes', '4.0-10.0')
    esr = data.get('esr', '10-30')
    pct = data.get('pct', '<0.1')
    allergy = data.get('allergy', 'нет')
    
    if not localization:
        return jsonify({"error": "Выберите локализацию"}), 400
    
    crcl = calculate_crcl(age, weight, creatinine, sex)
    risk_level = determ


ine_risk_level(hospital_days, risk_factors)
    protocol = get_protocol(localization, risk_level)
    if not protocol:
        return jsonify({"error": f"Нет протокола для {localization} и уровня {risk_level}"}), 404
    
    lab = interpret_lab(leukocytes, esr, pct)
    sofa_text = ""
    if sofa < 2:
        sofa_text = "Низкий риск смертности (<10%)"
    elif sofa < 6:
        sofa_text = "Умеренный риск (10-20%)"
    elif sofa < 12:
        sofa_text = "Высокий риск (30-40%)"
    else:
        sofa_text = "Очень высокий риск (>50%)"
    
    return jsonify({
        "stratification": risk_level,
        "crcl": round(crcl, 1),
        "sofa": sofa,
        "sofa_text": sofa_text,
        "lab": lab,
        "line1": protocol["line1"],
        "line2": protocol["line2"],
        "line3": protocol["line3"],
        "allergy_alt": protocol["allergy_alt"],
        "renal_alt": protocol["renal_alt"],
        "note": protocol["note"],
        "allergy_warning": "Внимание: аллергия на {}".format(allergy) if allergy != "нет" else None
    })

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=8080, debug=False)
