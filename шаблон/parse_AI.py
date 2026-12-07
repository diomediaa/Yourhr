import requests
from bs4 import BeautifulSoup
import time
import random
import pandas as pd


def get_vacancies_simple():
    base_url = "https://ufa.hh.ru/search/vacancy"
    params = {
        "text": "Python",
        "area": "99",  # Уфа
        "page": 0  # Начнем с первой страницы
    }

    # ВАЖНО: Подделываем User-Agent, чтобы сайт думал, что мы обычный браузер
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7"
    }

    all_vacancies = []
    max_pages = 5

    print("Начинаем парсинг (с эмуляцией браузера)...")

    for page in range(max_pages):
        params["page"] = page

        try:
            response = requests.get(base_url, params=params, headers=headers)

            # Проверка на блокировку
            if response.status_code != 200:
                print(f"Ошибка доступа: {response.status_code}. Возможно, сайт заблокировал IP.")
                break

            soup = BeautifulSoup(response.text, 'html.parser')

            # Ищем карточки вакансий.
            # Селектор может меняться, но обычно это div с классом, содержащим 'vacancy-card' или li в списке
            # На hh.ru сейчас карточки часто лежат в тегах <a> с классом 'HH-LinkModifier' внутри списка вакансий
            # Но надежнее искать контейнеры. Попробуем универсальный поиск по структуре hh.ru

            # Внимание: hh.ru часто меняет классы. Если этот селектор не сработает,
            # значит, верстка обновилась, и нужно смотреть через "Inspect Element" актуальный класс.
            # Сейчас попробуем найти ссылки на вакансии
            vacancies_on_page = soup.find_all('a', class_='HH-LinkModifier', href=lambda x: x and '/vacancy/' in x)

            count = len(vacancies_on_page)
            print(f"Парсим страницу {page + 1}: найдено ссылок на вакансии: {count}")

            if count == 0:
                print("На этой странице вакансий не найдено (возможно, конец выдачи или блокировка).")
                # Не прерываем сразу, иногда пустые страницы бывают в середине, пробуем дальше
                # Но если 2 страницы подряд пустые - стоп
                if page > 0:
                    # Можно добавить проверку, была ли предыдущая тоже 0
                    pass

            # Здесь можно добавить логику сбора деталей каждой вакансии
            # Для теста просто сохраним ссылки
            for vac in vacancies_on_page:
                link = "https://hh.ru" + vac['href']
                title = vac.get_text(strip=True)
                all_vacancies.append({'title': title, 'link': link})

            # Имитация человеческого поведения: пауза от 2 до 5 секунд
            sleep_time = random.uniform(2.0, 5.0)
            print(f"Пауза {sleep_time:.2f} сек перед следующим запросом...")
            time.sleep(sleep_time)

        except Exception as e:
            print(f"Произошла ошибка на странице {page}: {e}")
            break

    if all_vacancies:
        df = pd.DataFrame(all_vacancies)
        df.to_csv("vacancies_fixed.csv", index=False, encoding="utf-8-sig")
        print(f"\nГотово! Сохранено {len(all_vacancies)} вакансий в файл vacancies_fixed.csv")
    else:
        print("\nНе удалось найти ни одной вакансии. Скорее всего, сработала защита hh.ru.")
        print("Попробуй вариант с API (см. ниже).")


if __name__ == "__main__":
    get_vacancies_simple()
