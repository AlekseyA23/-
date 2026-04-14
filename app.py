import streamlit as st
import sqlite3
import json
import os

# Инициализация БД (как в предыдущих примерах, но с проверкой на повторный запуск)
DB_NAME = "skat_bot.db"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('''CREATE TABLE IF NOT EXISTS pathogens (id INTEGER PRIMARY KEY, name TEXT NOT NULL, drug_sensitivity TEXT NOT NULL)''')
    cur.execute('''CREATE TABLE IF NOT EXISTS empiric_protocols (id INTEGER PRIMARY KEY, localization TEXT NOT NULL, first_line TEXT NOT NULL, second_line TEXT NOT NULL, note TEXT)''')
    cur.execute('''CREATE TABLE IF NOT EXISTS drugs (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, typical_dose_adult TEXT, renal_adjustment TEXT, pregnancy_category TEXT)''')
    
    cur.execute("SELECT COUNT(*) FROM empiric_protocols")
    if cur.fetchone()[0] == 0:
        empiric_data = [("Пневмония (внебольничная)", "Амоксициллин/клавуланат", "Цефтриаксон + Азитромицин", "При аллергии на пенициллины - макролиды"), ("Пневмония (нозокомиальная)", "Пиперациллин/тазобактам", "Меропенем", "При риске МРЗС + ванкомицин"), ("Инфекция мочевыводящих путей", "Цефтриаксон", "Левофлоксацин", "При цистите возможно фосфомицин однократно"), ("Интраабдоминальная инфекция", "Цефтриаксон + Метронидазол", "Пиперациллин/тазобактам", "При тяжелом течении - карбапенемы"), ("Сепсис (неизвестный очаг)", "Меропенем", "Пиперациллин/тазобактам + ванкомицин", "Деэскалация через 48-72ч")]
        cur.executemany("INSERT INTO empiric_protocols (localization, first_line, second_line, note) VALUES (?,?,?,?)", empiric_data)
    
    cur.execute("SELECT COUNT(*) FROM drugs")
    if cur.fetchone()[0] == 0:
        drugs_data = [("Цефтриаксон", "1-2 г 1 раз/сут в/в или в/м", "Креатинин >30: без изменений", "C"), ("Меропенем", "1 г 3 раза/сут в/в (до 2 г 3 р/сут при тяжелой инфекции)", "Коррекция при клиренсе <50", "B"), ("Амоксициллин/клавуланат", "1.2 г 3 раза/сут в/в", "При клиренсе <30 - каждые 12 ч", "B"), ("Ванкомицин", "15-20 мг/кг каждые 8-12 ч, целевая концентрация 10-20 мг/л", "По клиренсу креатинина", "C"), ("Левофлоксацин", "500 мг 1-2 раза/сут внутрь или в/в", "При клиренсе <50 - коррекция", "C")]
        cur.executemany("INSERT INTO drugs (name, typical_dose_adult, renal_adjustment, pregnancy_category) VALUES (?,?,?,?)", drugs_data)
    
    cur.execute("SELECT COUNT(*) FROM pathogens")
    if cur.fetchone()[0] == 0:
        pathogens_data = [("E. coli", '{"цефтриаксон": "R", "амоксициллин/клавуланат": "S", "меропенем": "S", "левофлоксацин": "I"}'), ("K. pneumoniae", '{"цефтриаксон": "R", "амоксициллин/клавуланат": "R", "меропенем": "S", "левофлоксацин": "S"}'), ("P. aeruginosa", '{"цефтриаксон": "R", "пиперациллин/тазобактам": "S", "меропенем": "S", "цефепим": "S"}'), ("S. aureus (MSSA)", '{"оксациллин": "S", "цефтриаксон": "S", "ванкомицин": "S", "клиндамицин": "S"}'), ("S. aureus (MRSA)", '{"оксациллин": "R", "ванкомицин": "S", "линезолид": "S", "клиндамицин": "R"}')]
        cur.executemany("INSERT INTO pathogens (name, drug_sensitivity) VALUES (?,?)", pathogens_data)
    conn.commit()
    conn.close()

def get_empiric(loc):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT first_line, second_line, note FROM empiric_protocols WHERE localization LIKE ?", (f"%{loc}%",))
    row = cur.fetchone()
    conn.close()
    return row

def get_targeted(pathogen):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT drug_sensitivity FROM pathogens WHERE name = ?", (pathogen,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    sens = json.loads(row[0])
    sensitive = [d for d, s in sens.items() if s == "S"]
    result = []
    for d in sensitive[:3]:
        cur2 = conn.cursor()
        cur2.execute("SELECT typical_dose_adult FROM drugs WHERE name = ?", (d,))
        dose = cur2.fetchone()
        result.append((d, dose[0] if dose else "дозу уточните"))
    conn.close()
    return result

def check_allergy(drug, allergy):
    if not allergy or allergy == "нет":
        return False
    a = allergy.lower()
    if "пенициллин" in a and drug in ["амоксициллин/клавуланат", "пиперациллин/тазобактам"]:
        return True
    if "цефалоспорин" in a and drug in ["цефтриаксон", "цефепим"]:
        return True
    return False

# --- Интерфейс Streamlit ---
st.set_page_config(page_title="СКАТ-бот", page_icon="💊")
st.title("💊 Чат-бот СКАТ")
st.caption("Выбор антибактериальной терапии на основе локального протокола и антибиотикограммы")

init_db()

tab1, tab2 = st.tabs(["🦠 Эмпирическая терапия", "🔬 Целенаправленная терапия"])

with tab1:
    localization = st.text_input("Локализация инфекции", placeholder="Например: Пневмония (внебольничная), ИМВП, Сепсис")
    allergy = st.text_input("Аллергия (если есть)", placeholder="пенициллины / цефалоспорины / нет")
    if st.button("Получить рекомендацию", key="emp"):
        if localization:
            res = get_empiric(localization)
            if res:
                first, second, note = res
                st.success(f"**1-я линия:** {first}")
                st.info(f"**2-я линия:** {second}")
                st.caption(f"📌 {note}")
                if allergy and allergy != "нет":
                    drug_check = first.split()[0]
                    if check_allergy(drug_check, allergy):
                        st.warning(f"⚠️ Внимание: возможна перекрестная аллергия на {drug_check} при аллергии на {allergy}. Согласуйте с врачом.")
            else:
                st.error("Протокол для данной локализации не найден.")
        else:
            st.warning("Введите локализацию")

with tab2:
    pathogen = st.text_input("Возбудитель", placeholder="E. coli, K. pneumoniae, S. aureus (MRSA)...")
    allergy2 = st.text_input("Аллергия", placeholder="пенициллины / цефалоспорины / нет", key="all2")
    if st.button("Получить рекомендацию", key="tar"):
        if pathogen:
            res = get_targeted(pathogen)
            if res is None:
                st.error("Возбудитель не найден в локальной антибиотикограмме.")
            elif not res:
                st.warning("Нет препаратов с чувствительностью.")
            else:
                st.success(f"Рекомендация для {pathogen}:")
                for drug, dose in res:
                    st.markdown(f"- **{drug}** — {dose}")
                    if check_allergy(drug, allergy2):
                        st.warning(f"⚠️ Перекрестная аллергия на {drug} при аллергии на {allergy2}")
        else:
            st.warning("Введите возбудителя")
