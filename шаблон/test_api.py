import re
import time
import random
import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

VACANCY_URL_RE = re.compile(r"/vacancy/\d+")

def get_vacancies_selenium():
    options = Options()
    # options.add_argument("--headless=new")
    options.add_argument(
        f"https://ufa.hh.ru/search/vacancy?text=Python&area=99&L_save_area=true&hhtmFrom=vacancy_search_filter&search_field=name&search_field=company_name&search_field=description&enable_snippets=false&professional_role=156&professional_role=160&professional_role=10&professional_role=12&professional_role=150&professional_role=25&professional_role=165&professional_role=36&professional_role=96&professional_role=164&professional_role=104&professional_role=157&professional_role=107&professional_role=112&professional_role=113&professional_role=148&professional_role=114&professional_role=116&professional_role=121&professional_role=124&professional_role=126"
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    driver = webdriver.Chrome(options=options)

    all_vacancies = {}
    max_pages = 5

    try:
        for page in range(max_pages):
            url = ("https://ufa.hh.ru/search/vacancy?text=Python&area=99&per_page=50"
                
                f"?text=Python&area=99&search_field=name&page={page}"
            )
            print(f"\nОткрываем страницу {page + 1}...")
            driver.get(url)

            found_on_page = []

            # Способ 1: ждём ссылки с названием вакансии по data-qa
            try:
                WebDriverWait(driver, 20).until(
                    EC.presence_of_all_elements_located(
                        (By.CSS_SELECTOR, 'a[data-qa="serp-item__title"]')
                    )
                )
                time.sleep(random.uniform(2, 4))
                soup = BeautifulSoup(driver.page_source, "html.parser")

                for a in soup.select('a[data-qa="serp-item__title"]'):
                    href = a.get("href", "")
                    title = a.get_text(strip=True)
                    if title and VACANCY_URL_RE.search(href):
                        if href.startswith("/"):
                            href = "https://hh.ru" + href
                        found_on_page.append({"title": title, "link": href})
            except Exception:
                print("data-qa селектор не сработал, пробуем запасной способ...")

            # Способ 2 (запасной): ищем ВСЕ ссылки на вакансии по шаблону /vacancy/<число>
            if not found_on_page:
                soup = BeautifulSoup(driver.page_source, "html.parser")
                for a in soup.find_all("a", href=VACANCY_URL_RE.search):
                    href = a["href"]
                    title = a.get_text(strip=True) or "(без названия)"
                    if href.startswith("/"):
                        href = "https://hh.ru" + href
                    found_on_page.append({"title": title, "link": href})

            print(f"Найдено вакансий на странице: {len(found_on_page)}")

            if not found_on_page:
                with open(f"debug_page_{page + 1}.html", "w", encoding="utf-8") as f:
                    f.write(driver.page_source)
                print("Ничего не найдено, страница сохранена в debug_page_{}.html".format(page + 1))
                break

            for v in found_on_page:
                # словарь с ключом-ссылкой сам убирает дубли
                all_vacancies[v["link"]] = v["title"]
            # Если вак меньше 50 нет смысла перехода на след стр
            if len(found_on_page) < 50:
                break
            pause = random.uniform(8, 15)
            print(f"Пауза {pause:.1f} сек перед следующей страницей...")
            time.sleep(pause)

    finally:
        driver.quit()

    if all_vacancies:
        df = pd.DataFrame(
            [{"title": t, "link": l} for l, t in all_vacancies.items()]
        )
        df.to_csv("vacancies_selenium.csv", index=False, encoding="utf-8-sig")
        print(f"\nГотово! Уникальных вакансий: {len(df)}, сохранено в vacancies_selenium.csv")
        print(df.to_string(index=False))
    else:
        print("\nВакансий не найдено.")

if __name__ == "__main__":
    get_vacancies_selenium()
