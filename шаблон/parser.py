import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import random

def scrape_hh_vacancies(query, pages=3):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }

    vacancies_data = []

    for page in range(pages):
        url = f"https://ufa.hh.ru/search/vacancy?text=Python&area=99&L_save_area=true&hhtmFrom=vacancy_search_filter&search_field=name&search_field=company_name&search_field=description&enable_snippets=false&professional_role=156&professional_role=160&professional_role=10&professional_role=12&professional_role=150&professional_role=25&professional_role=165&professional_role=36&professional_role=96&professional_role=164&professional_role=104&professional_role=157&professional_role=107&professional_role=112&professional_role=113&professional_role=148&professional_role=114&professional_role=116&professional_role=121&professional_role=124&professional_role=126"
        print(f"Парсим страницу {page + 1}: {url}")

        response = requests.get(url, headers=headers)

        if response.status_code != 200:
            print("Ошибка запроса:", response.status_code)
            continue

        soup = BeautifulSoup(response.text, "html.parser")

        vacancy_blocks = soup.find_all("div", {"data-qa": "vacancy-serp__vacancy"})
        print(f"Найдено вакансий: {len(vacancy_blocks)}")

        for v in vacancy_blocks:
            try:
                title_elem = v.find("span", {"data-qa": "serp-item__title-text"})
                link_elem = v.find("a", {"data-qa": "serp-item__title"})
                company_elem = v.find("span", {"data-qa": "vacancy-serp__vacancy-employer-text"})
                salary_elem = v.find("span", {"data-qa": "vacancy-serp__vacancy-compensation"})

                title = title_elem.text.strip() if title_elem else "Нет названия"
                link = link_elem["href"] if link_elem else "Нет ссылки"
                company = company_elem.text.strip() if company_elem else "Компания не указана"
                if not salary_elem:
                    salary_elem = v.find("span", string=lambda text: text and "₽" in text)

                salary = "Зарплата не указана"

                for span in v.find_all("span"):
                    if span.text and "₽" in span.text:
                        salary = span.text.strip()
                        break

                vacancies_data.append({
                    "Название": title,
                    "Компания": company,
                    "Зарплата": salary,
                    "Ссылка": link
                })

                print(f"  {title[:50]} - {company}")

            except Exception as e:
                print("Ошибка парсинга:", e)

        time.sleep(random.uniform(2, 4))

    return vacancies_data


if __name__ == "__main__":
    vacancies = scrape_hh_vacancies("Python", pages=5)

    if vacancies:
        df = pd.DataFrame(vacancies)
        df.to_csv("vacancies.csv", index=False, encoding="utf-8-sig")

        print("\n" + "="*50)
        print(f"Всего вакансий: {len(vacancies)}")
    else:
        print("Ничего не найдено")
