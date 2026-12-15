# -*- coding: utf-8 -*-
# перед запуском в консоль ввести pip install -r requirments.txt
import re
import os
import json
import sys
import time
import random
import sqlite3
import subprocess
import statistics
import threading
import importlib.util
from concurrent.futures import ThreadPoolExecutor
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from db import create_database, DB_NAME
from failed_handler import write_failed_links, retry_failed, load_failed_links
from dotenv import load_dotenv

load_dotenv()

def env_int(name, default=None):
    """Читает переменную из .env и возвращает число; пусто или строки нет — дефолт."""
    raw = os.getenv(name)
    return int(raw) if raw else default


def ensure_lxml():
    """Проверяет lxml и ставит его через pip, если не найден.
    Возвращает имя парсера для BeautifulSoup."""
    if importlib.util.find_spec("lxml") is not None:
        return "lxml"
    print("lxml не найден — устанавливаем через pip...")
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "lxml"]
        )
        return "lxml"
    except Exception as e:
        print(f"Установить lxml не удалось ({e}) — работаем на html.parser (медленнее).")
        return "html.parser"


BS_PARSER = ensure_lxml()


# Константы
VACANCY_URL_RE = re.compile(r"/vacancy/(\d+)")

BATCH_SIZE = env_int("BATCH_SIZE")       # страховка: максимум вакансий в пачке (пусто = без лимита)
MAX_SEARCH_PAGES = env_int("MAX_SEARCH_PAGES", 5)   # сколько страниц выдачи обходим за один прогон
MAX_BROWSERS = env_int("MAX_BROWSERS", 10)      # сколько Хромов работают одновременно
TABS_PER_WINDOW = env_int("TABS_PER_WINDOW", 5)    # сколько вкладок каждый Хром держит открытыми за раз

# Шаблон поисковой ссылки hh.ru: берётся из env.example,
# {page} — номер страницы выдачи, подставляется при обходе
SEARCH_URL = os.getenv(
    "HH_SEARCH_URL",
    "https://hh.ru/search/vacancy"
    "?text=Python%20OR%20Django%20OR%20FastAPI%20OR%20питон%20OR%20Flask%20OR%20backend-разработчик"
    "&area=113&per_page=50&page={page}",
)


PAGE_LOAD_TIMEOUT = env_int("PAGE_LOAD_TIMEOUT", 60)  # потолок загрузки одной страницы (вместо 300 сек по умолчанию)
SCRIPT_TIMEOUT = env_int("SCRIPT_TIMEOUT", 30)     # страховка на JS-скрипты

# Плавающие таймауты (секунды)
PAGE_TIMEOUT_MIN = env_int("PAGE_TIMEOUT_MIN", 20)    # спокойное время: признаём провал быстро
PAGE_TIMEOUT_MAX = env_int("PAGE_TIMEOUT_MAX", 60)    # потолок: мёртвая страница не висит вечно
SKILL_TIMEOUT_MIN = env_int("SKILL_TIMEOUT_MIN", 8)
SKILL_TIMEOUT_MAX = env_int("SKILL_TIMEOUT_MAX", 20)

# Счётчики прогона: увеличиваются из разных потоков, поэтому под Lock
RUN_STATS = {
    "parsed_ok": 0,        # успешно разобраны
    "no_skills": 0,        # разобраны, но без навыков
    "open_failures": 0,    # вкладка не открылась
    "parse_failures": 0,   # не дождались страницу / ошибка разбора
    "db_new": 0,           # записано новых в базу
    "db_dup": 0,           # дублей
}
stats_lock = threading.Lock()


def bump(key, n=1):
    with stats_lock:
        RUN_STATS[key] += n


class AdaptiveTimeout:
    """Следит за реальной скоростью загрузки страниц и держит лимит
    с запасом над ней. Ограничен снизу и сверху."""
    def __init__(self, min_t, max_t, window=10, slack=1.5, margin=5):
        self.min_t = min_t      # минимальный таймаут (спокойное время)
        self.max_t = max_t      # потолок: мёртвая страница не висит вечно
        self.window = window    # сколько последних замеров учитываем
        self.slack = slack      # запас над средним временем загрузки
        self.margin = margin    # плюс постоянная прибавка в секундах
        self.history = []

    def update(self, load_time):
        """Замер: сколько секунд реально заняла загрузка."""
        if load_time > 0:
            self.history.append(load_time)
            if len(self.history) > self.window:
                self.history.pop(0)

    def current(self):
        if not self.history:
            return self.min_t
        avg = statistics.mean(self.history)
        return min(self.max_t, max(self.min_t, avg * self.slack + self.margin))


# Синонимы навыков: приводим разные написания к каноничному имени.
SKILL_ALIASES = {
    "питон": "python",
    "py": "python",
    "golang": "go",
    "js": "javascript",
    "nodejs": "node.js",
    "node js": "node.js",
    "nest.js": "nestjs",
    "ts": "typescript",
    "postgres": "postgresql",
    "постгрес": "postgresql",
    "джанго": "django",
    "django framework": "django",
    "django rest framework": "drf",
    "rest api": "rest",
    "бэкенд разработка": "бэкенд",
    "бекенд": "бэкенд",
    "backend": "бэкенд",
    "backend разработка": "бэкенд",
    "k8s": "kubernetes",
    "докер": "docker",
    "кубернетес": "kubernetes",
    "gitlab ci": "gitlab",
    "gitlab ci/cd": "gitlab",
    "ci/cd": "ci",
}


def normalize_skill(name):
    """Приводит навык к каноничному написанию: чистка невидимых символов,
    нижний регистр, замена по словарю синонимов."""
    cleaned = re.sub(r'[\u200b\u200c\u200d\ufeff]', '', name).strip().lower()
    return SKILL_ALIASES.get(cleaned, cleaned)


# Селекторы блока навыков — от узкого к широкому (вёрстка Magritte)
SKILL_SELECTORS = [
    '.vacancy-skill-list [data-qa="skills-element"] .magritte-tag__label',
    'ul[class*="vacancy-skill-list"] li[data-qa="skills-element"] div[class*="magritte-tag__label"]',
    '[data-qa="skills-element"] .magritte-tag__label',
    '[data-qa="skills-element"]',
]

DEBUG_DUMP_LIMIT = 5  # сколько дампов максимально сохраняем за прогон
debug_dumps_done = 0
debug_lock = threading.Lock()

USER_AGENT = (
    "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def make_options(worker_id):
    """Настройки Хрома: окно за пределами экрана + режим экономии трафика.
    eager — не ждать полной загрузки страницы, DOM уже отдаётся.
    Картинки и CSS выключены: они не нужны для извлечения данных."""
    options = Options()
    options.page_load_strategy = "eager"
    options.add_argument(USER_AGENT)
    options.add_argument(f"--user-data-dir=C:\\temp\\yourhr_chrome_{worker_id}")
    options.add_argument("--window-position=-32000,-32000")
    options.add_argument("--window-size=1280,1024")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-extensions")
    # ВАЖНО: если после включения stylesheets селекторы перестанут находить
    # навыки — убери только строку "stylesheets", картинки можно не трогать.
    prefs = {
        "profile.managed_default_content_settings.images": 2,
        "profile.managed_default_content_settings.stylesheets": 2,
    }
    options.add_experimental_option("prefs", prefs)
    # Полностью без интерфейса (раскомментируй, если захочешь):
    # options.add_argument("--headless=new")
    return options


def fix_currency(code):
    if code == "RUR":
        return "RUB"
    return code


def extract_jsonld(soup):
    """Ищет блок JSON-LD со схемой JobPosting — hh.ru кладёт его для поисковиков."""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or script.get_text())
        except Exception:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        if isinstance(items, dict):
            items = [items]
        for obj in items:
            if isinstance(obj, dict) and obj.get("@type") == "JobPosting":
                return obj
    return None


def extract_skills_from_state(html_text):
    """Вытаскивает навыки из JSON-состояния страницы.
    Понимает и массив строк, и массив объектов {"name": ...}, и экранированные кавычки."""
    src = html_text.replace('\\"', '"')   # снимаем экранирование кавычек
    skills = []
    seen = set()

    for m in re.finditer(r'"keySkills"\s*:\s*(\[[^\[\]]*\])', src):
        block = m.group(1)
        # случай массива объектов: [{"name": "Python", ...}, ...]
        names = re.findall(r'"name"\s*:\s*"([^"]+)"', block)
        # случай массива строк: ["Python", "Django"]
        if not names:
            names = re.findall(r'"([^"]+)"', block)
        for name in names:
            name = re.sub(r'[\u200b\u200c\u200d\ufeff]', '', name).strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                skills.append(name)
    return skills


def parse_salary(text):
    """'от 150 000 руб.' -> (150000, None, 'RUB'); без зарплаты -> (None, None, None)"""
    if not text:
        return None, None, None
    text = text.replace("\u2009", "").replace(" ", "").replace("\xa0", "")
    currency = "RUB" if "руб" in text or "₽" in text else None
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    if not numbers:
        return None, None, currency
    if text.startswith("от") and len(numbers) == 1:
        return numbers[0], None, currency
    if text.startswith("до") and len(numbers) == 1:
        return None, numbers[0], currency
    return numbers[0], numbers[-1], currency


def parse_vacancy_page(soup, html_text):
    """Парсит страницу вакансии: сначала JSON-LD (надёжный слой),
    затем навыки из JSON-состояния, затем запасные селекторы вёрстки."""
    result = {
        "company": None,
        "salary_from": None,
        "salary_to": None,
        "currency": None,
        "published_at": None,
        "skills": [],
    }

    # Слой 1: JSON-LD
    job = extract_jsonld(soup)
    if job:
        org = job.get("hiringOrganization")
        if isinstance(org, list):
            org = org[0] if org else None
        if isinstance(org, dict):
            result["company"] = org.get("name")

        sal = job.get("baseSalary")
        if isinstance(sal, dict):
            value = sal.get("value") or {}
            result["currency"] = fix_currency(sal.get("currency") or value.get("currency"))
            result["salary_from"] = value.get("minValue")
            result["salary_to"] = value.get("maxValue")

        if job.get("datePosted"):
            result["published_at"] = job.get("datePosted")

        skills_field = job.get("skills")
        if isinstance(skills_field, str):
            result["skills"] = [s.strip() for s in re.split(r"[,;]", skills_field) if s.strip()]
        elif isinstance(skills_field, list):
            result["skills"] = [str(s).strip() for s in skills_field if str(s).strip()]

    # Навыки из JSON-состояния страницы (основной слой)
    if not result["skills"]:
        result["skills"] = extract_skills_from_state(html_text)

    # Слой 2: запасные селекторы (если JSON чего-то не дал)
    if result["company"] is None:
        comp = (
            soup.select_one('[data-qa="vacancy-company-name"]')
            or soup.select_one('a[data-qa="vacancy-view-company-name"]')
            or soup.select_one('[data-qa="vacancy-view-company-name"]')
        )
        if comp:
            result["company"] = comp.get_text(strip=True)

    if result["salary_from"] is None and result["salary_to"] is None:
        sal_tag = (
            soup.select_one('[data-qa="vacancy-salary"]')
            or soup.select_one('[data-qa="vacancy-salary-compensation-type-net"]')
            or soup.select_one('[data-qa="vacancy-view-salary"]')
        )
        if sal_tag:
            s_from, s_to, currency = parse_salary(sal_tag.get_text(strip=True))
            result["salary_from"] = s_from
            result["salary_to"] = s_to
            result["currency"] = currency or result["currency"]

    # Навыки из вёрстки Magritte (резервный слой)
    if not result["skills"]:
        for sel in SKILL_SELECTORS:
            nodes = soup.select(sel)
            names = []
            for n in nodes:
                text = re.sub(r'[\u200b\u200c\u200d\ufeff]', '', n.get_text(strip=True))
                if text:
                    names.append(text)
            if names:
                result["skills"] = names
                break

    if not result["published_at"]:
        date_tag = soup.select_one('time[itemprop="datePosted"]')
        if date_tag:
            result["published_at"] = date_tag.get("datetime") or date_tag.get_text(strip=True)

    return result, job


def extract_skills_selenium(driver, timeout=8):
    """Читает навыки из живого DOM, дожидаясь отрисовки блока (до timeout секунд)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for sel in SKILL_SELECTORS:
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                names = []
                for e in els:
                    text = re.sub(r'[\u200b\u200c\u200d\ufeff]', '', e.text).strip()
                    if text:
                        names.append(text)
            except Exception:
                names = []
            if names:
                return names
        time.sleep(0.3)
    return []


def save_vacancy(v):
    """Записывает разобранную вакансию в базу. Новым — полная запись,
    дублям без навыков — дозапись навыков. Возвращает True, если запись новая."""
    connection = sqlite3.connect(DB_NAME, timeout=30)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    cur = connection.cursor()

    company = v.get("company") or "Неизвестная компания"
    cur.execute("INSERT OR IGNORE INTO companies (name) VALUES (?)", (company,))
    cur.execute("SELECT id FROM companies WHERE name = ?", (company,))
    company_id = cur.fetchone()[0]

    try:
        cur.execute(
            """INSERT INTO vacancies
               (company_id, title, salary_from, salary_to, currency, work_format,
                source, source_url, is_active, published_at)
               VALUES (?, ?, ?, ?, ?, ?, 'hh', ?, 1, ?)""",
            (company_id, v["title"], v.get("salary_from"), v.get("salary_to"),
             v.get("currency"), v.get("work_format"), v["link"], v.get("published_at")),
        )
        vacancy_id = cur.lastrowid
        is_new = True
        has_skills = False
    except sqlite3.IntegrityError:
        is_new = False
        # дубль: находим существующую запись по ссылке
        cur.execute("SELECT id FROM vacancies WHERE source_url = ?", (v["link"],))
        row = cur.fetchone()
        vacancy_id = row[0] if row else None
        has_skills = False
        if vacancy_id is not None:
            cur.execute(
                "SELECT COUNT(*) FROM vacancy_skills WHERE vacancy_id = ?", (vacancy_id,)
            )
            has_skills = cur.fetchone()[0] > 0

    # навыки пишем для новых вакансий и для дублей, у которых их ещё нет
    if vacancy_id is not None and (is_new or not has_skills):
        for skill_name in v.get("skills", []):
            sname = normalize_skill(skill_name)
            cur.execute("INSERT OR IGNORE INTO skills (name) VALUES (?)", (sname,))
            cur.execute("SELECT id FROM skills WHERE name = ?", (sname,))
            skill_id = cur.fetchone()[0]
            cur.execute(
                "INSERT OR IGNORE INTO vacancy_skills (vacancy_id, skill_id, is_required) VALUES (?, ?, 1)",
                (vacancy_id, skill_id),
            )

    connection.commit()
    connection.close()
    return is_new


def save_vacancy_retry(v, attempts=3):
    """Повторяем запись при блокировке базы — прогон не должен умирать."""
    for i in range(attempts):
        try:
            return save_vacancy(v)
        except sqlite3.OperationalError as e:
            if "locked" in str(e) and i < attempts - 1:
                time.sleep(2 * (i + 1))
                continue
            raise


def collect_links(driver):
    """Собираем ссылки и названия с поисковой выдачи.
    Конец выдачи определяем по пагинации и по отсутствию новых ссылок,
    а не по счётчику карточек."""
    page_timeout = AdaptiveTimeout(PAGE_TIMEOUT_MIN, PAGE_TIMEOUT_MAX)
    all_vacancies = {}

    for page in range(MAX_SEARCH_PAGES):
        url = SEARCH_URL.format(page=page)

        print(f"\nОткрываем страницу {page + 1}...")
        driver.get(url)

        found_on_page = []
        soup = None

        try:
            t0 = time.time()
            WebDriverWait(driver, page_timeout.current()).until(
                EC.presence_of_all_elements_located(
                    (By.CSS_SELECTOR, 'a[data-qa="serp-item__title"]')
                )
            )
            page_timeout.update(time.time() - t0)
            time.sleep(random.uniform(1, 2))
            soup = BeautifulSoup(driver.page_source, BS_PARSER)

            for a in soup.select('a[data-qa="serp-item__title"]'):
                href = a.get("href", "")
                title = a.get_text(strip=True)
                if title and VACANCY_URL_RE.search(href):
                    if href.startswith("/"):
                        href = "https://hh.ru" + href
                    found_on_page.append({"title": title, "link": href})
        except Exception:
            print("data-qa селектор не сработал, пробуем запасной способ...")

        if not found_on_page:
            if soup is None:
                soup = BeautifulSoup(driver.page_source, BS_PARSER)
            for a in soup.find_all("a", href=VACANCY_URL_RE.search):
                href = a["href"]
                title = a.get_text(strip=True) or "(без названия)"
                if href.startswith("/"):
                    href = "https://hh.ru" + href
                found_on_page.append({"title": title, "link": href})

        # Сколько всего страниц у выдачи — читаем из блока пагинации
        total_pages = 1
        if soup is not None:
            for a in soup.select('a[data-qa="pager-page"]'):
                m = re.search(r"page=(\d+)", a.get("href", ""))
                if m:
                    total_pages = max(total_pages, int(m.group(1)) + 1)
        print(f"Найдено вакансий на странице: {len(found_on_page)} | всего страниц у выдачи: {total_pages}")

        if not found_on_page:
            with open(f"debug_page_{page + 1}.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            print(f"Ничего не найдено, страница сохранена в debug_page_{page + 1}.html")
            break

        # Новизна вместо счётчика: если ни одной новой ссылки — та же выдача
        before = len(all_vacancies)
        for v in found_on_page:
            all_vacancies[v["link"]] = v["title"]
        if len(all_vacancies) - before == 0:
            print("Новых вакансий страница не дала — завершаем обход")
            break

        # Реально последняя страница: следующей в пагинации нет
        if page + 1 >= total_pages:
            print("Это последняя страница выдачи")
            break

    return all_vacancies


def worker_job(args):
    """Один Хром обрабатывает свою пачку вакансий: по TABS_PER_WINDOW вкладок за раз.
    Каждой вакансии соответствует СВОЯ вкладка, чей хэндл мы запоминаем.
    Разобранная вакансия сразу пишется в базу.
    Зависшая вкладка закрывается и открывается повторно — ровно один раз."""
    global debug_dumps_done          # <-- фикс UnboundLocalError, не удалять
    worker_id, jobs = args

    driver = webdriver.Chrome(options=make_options(worker_id))
    driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT)   # зависшая страница снимется через 60 сек, а не 300
    driver.set_script_timeout(SCRIPT_TIMEOUT)

    # свои таймауты у каждого Хрома — у каждого своя сеть и своя очередь
    page_timeout = AdaptiveTimeout(PAGE_TIMEOUT_MIN, PAGE_TIMEOUT_MAX)
    skill_timeout = AdaptiveTimeout(SKILL_TIMEOUT_MIN, SKILL_TIMEOUT_MAX)

    results = []
    failed = []   # сюда складываем неразобранные вакансии
    try:
        main_handle = driver.current_window_handle

        for start in range(0, len(jobs), TABS_PER_WINDOW):
            group = jobs[start:start + TABS_PER_WINDOW]

            # Открываем вкладки группы и запоминаем хэндл каждой
            handles_before = set(driver.window_handles)
            for link, title in group:
                try:
                    driver.execute_script("window.open(arguments[0], '_blank');", link)
                except Exception as e:
                    print(f"    ! [Хром {worker_id}] не удалось открыть вкладку: {e}")
                    failed.append({"title": title, "link": link})
                    bump("open_failures")
                time.sleep(random.uniform(0.1, 0.3))

            new_handles = [h for h in driver.window_handles if h not in handles_before]
            handle_by_index = dict(zip(range(len(group)), new_handles))

            time.sleep(random.uniform(1, 2))  # даём вкладкам начать загрузку

            # Парсим каждую вкладку по её собственному хэндлу
            for i, (link, title) in enumerate(group, 1):
                vacancy_id = VACANCY_URL_RE.search(link).group(1)
                handle = handle_by_index.get(i - 1)
                extra = None
                parse_error = None

                # Попытка 1 — обычная. Попытка 2 — страница открывается заново в новой вкладке.
                for attempt in (1, 2):
                    if attempt == 2:
                        # застрявшая вкладка: закрываем и открываем страницу повторно
                        try:
                            if handle and handle in driver.window_handles:
                                driver.switch_to.window(handle)
                                driver.close()
                        except Exception:
                            pass
                        driver.switch_to.window(main_handle)
                        try:
                            driver.execute_script("window.open(arguments[0], '_blank');", link)
                            handle = driver.window_handles[-1]
                            print(f"    ~ [Хром {worker_id}] [{title[:40]}] не загрузилась — открываем повторно")
                        except Exception as e:
                            parse_error = e
                            break

                    try:
                        if handle is None or handle not in driver.window_handles:
                            raise RuntimeError("вкладка с этой вакансией не найдена")

                        driver.switch_to.window(handle)

                        # ждём с плавающим таймаутом и замеряем
                        t0 = time.time()
                        WebDriverWait(driver, page_timeout.current()).until(
                            EC.presence_of_all_elements_located(
                                (By.CSS_SELECTOR, 'div[data-qa="vacancy-description"]')
                            )
                        )
                        page_timeout.update(time.time() - t0)

                        html_text = driver.page_source
                        soup = BeautifulSoup(html_text, BS_PARSER)
                        extra, job = parse_vacancy_page(soup, html_text)

                        # Навыки из живого DOM как последняя инстанция
                        if not extra["skills"]:
                            extra["skills"] = extract_skills_selenium(
                                driver, timeout=skill_timeout.current()
                            )
                        parse_error = None
                        break                   # разобралось — повтор не нужен
                    except Exception as e:
                        parse_error = e
                        extra = None
                        if attempt == 1:
                            time.sleep(random.uniform(1, 2))   # пауза перед повтором
                        continue

                if parse_error is not None or extra is None:
                    print(f"    ! [Хром {worker_id}] [{title[:50]}] не удалось разобрать: {parse_error}")
                    failed.append({"title": title, "link": link})
                    bump("parse_failures")
                    # закрываем вкладку, если успела открыться
                    try:
                        if handle and handle in driver.window_handles:
                            driver.switch_to.window(handle)
                            driver.close()
                    except Exception:
                        pass
                    driver.switch_to.window(main_handle)
                    continue

                # Отладка: навыков нет — диагностика и дамп страницы
                if not extra["skills"]:
                    markers = {
                        "keySkills": html_text.count("keySkills"),
                        "magritte-tag__label": html_text.count("magritte-tag__label"),
                        "skills-element": html_text.count("skills-element"),
                        "'Ключевые навыки'": html_text.count("Ключевые навыки"),
                    }
                    print(f"    ? [Хром {worker_id}] {vacancy_id}: навыков нет | маркеры: {markers}")
                    with debug_lock:
                        if debug_dumps_done < DEBUG_DUMP_LIMIT:
                            with open(f"debug_vacancy_{vacancy_id}.html", "w", encoding="utf-8") as f:
                                f.write(html_text)
                            debug_dumps_done += 1

                if extra["skills"]:
                    bump("parsed_ok")
                else:
                    bump("no_skills")

                # Пишем в базу сразу, по мере разбора
                extra["title"] = title
                extra["link"] = link
                if save_vacancy_retry(extra):
                    bump("db_new")
                    salary_str = ""
                    if extra.get("salary_from") or extra.get("salary_to"):
                        salary_str = (f"{extra.get('salary_from') or ''}–{extra.get('salary_to') or ''} "
                                      f"{extra.get('currency') or ''}").strip(" –")
                    print(f"  + [Хром {worker_id}] в базу: {title[:60]} | "
                          f"{salary_str or 'без вилки'} | skills: {len(extra.get('skills', []))}")
                else:
                    bump("db_dup")

                results.append(extra)
                print(f"  [Хром {worker_id}] ({start + i}/{len(jobs)}) {title[:60]} | skills: {len(extra.get('skills', []))}")

                # закрываем ТОЛЬКО обработанную вкладку
                try:
                    if handle and handle in driver.window_handles:
                        driver.switch_to.window(handle)
                        driver.close()
                except Exception:
                    pass
                driver.switch_to.window(main_handle)

    finally:
        driver.quit()

    return results, failed


def enrich_batch_parallel(batch):
    """Делим вакансии между Хромами и запускаем их параллельно."""
    workers = min(len(batch), MAX_BROWSERS)
    chunks = [batch[i::workers] for i in range(workers)]
    print(f"\nЗапускаем {workers} Хромов по {TABS_PER_WINDOW} вкладок "
          f"на {len(batch)} вакансий (по {len(batch) // workers + 1} на каждого)...")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        all_out = list(pool.map(worker_job, enumerate(chunks, 1)))

    enriched, all_failed = [], []
    for results, failed in all_out:
        enriched.extend(results)
        all_failed.extend(failed)
    return enriched, all_failed


def print_run_summary(total_in_batch):
    s = RUN_STATS
    errors = s["open_failures"] + s["parse_failures"]
    error_pct = (errors / total_in_batch * 100) if total_in_batch else 0

    print("\n" + "=" * 55)
    print("ИТОГИ ПРОГОНА")
    print("=" * 55)
    print(f"В пачке было вакансий:        {total_in_batch}")
    print(f"Разобрано успешно:            {s['parsed_ok']}")
    print(f"Разобрано без навыков:        {s['no_skills']}")
    print(f"Ошибок открытия вкладки:      {s['open_failures']}")
    print(f"Ошибок разбора страницы:      {s['parse_failures']}")
    print(f"Доля ошибок (с повторами):    {error_pct:.1f}%")
    print(f"Записано в базу: новых {s['db_new']}, дублей {s['db_dup']}")
    print("=" * 55)


def get_vacancies_selenium():
    driver = webdriver.Chrome(options=make_options(0))
    driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT)   # тот же лимит на сбор выдачи
    driver.set_script_timeout(SCRIPT_TIMEOUT)

    try:
        all_vacancies = collect_links(driver)
    finally:
        driver.quit()

    if not all_vacancies:
        print("\nВакансий не найдено.")
        return

    # Пачка: всё собранное + недогнанное с прошлых прогонов
    batch = list(all_vacancies.items())
    if BATCH_SIZE:                       # None или 0 = без лимита
        batch = batch[:BATCH_SIZE]

    # Догоняем то, что не разобралось в прошлый раз
    leftover = load_failed_links()
    if leftover:
        print(f"В failed_links.txt найдено {len(leftover)} вакансий с прошлых прогонов — добавляем в пачку.")
        batch.extend((item["link"], item["title"]) for item in leftover)

    # Дедупликация: одна вакансия не должна парситься дважды за прогон
    batch = list(dict(batch).items())

    print(f"\nСобрано ссылок: {len(all_vacancies)}. В пакет на обработку: {len(batch)}.")
    enriched, failed = enrich_batch_parallel(batch)

    # Автоповтор провалов этого прогона
    retry_enriched, still_failed = retry_failed(enrich_batch_parallel, failed)
    enriched.extend(retry_enriched)

    # Не разобралось даже с повтором — копим в файл до следующего прогона
    write_failed_links(still_failed)

    s = RUN_STATS
    print(f"\nВ базу: новых {s['db_new']}, дублей {s['db_dup']}")

    print_run_summary(len(batch))


if __name__ == "__main__":
    create_database()
    get_vacancies_selenium()
