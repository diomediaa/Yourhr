
"use strict";

/* =========================================================
   YOURHR — ОСНОВНОЙ FRONTEND
   ========================================================= */

const API_BASE_URL = window.location.origin;

const API = {
    vacancies: `${API_BASE_URL}/vacancies?limit=1000`,
    skills: `${API_BASE_URL}/skills`,
    companies: `${API_BASE_URL}/companies-data`,
    topCompanies: `${API_BASE_URL}/top-companies-data`,
    stats: `${API_BASE_URL}/stats/overview`,
};

const PROFILE_KEY = "yourhr.profile.v1";
const FAVORITES_KEY = "yourhr.favorites.v1";


/* =========================================================
   СОСТОЯНИЕ ПРИЛОЖЕНИЯ
   ========================================================= */

const state = {
    vacancies: [],
    skills: [],
    companies: [],
    topCompanies: [],
    favorites: [],

    profile: {
        name: "",
        lastName: "",
        email: "",
        role: "",
        format: "",
        skills: [],
    },

    search: "",
    companyFilter: "",
    salaryFilter: "",
    sort: "match",
};


/* =========================================================
   ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
   ========================================================= */

async function fetchJSON(url) {
    const response = await fetch(url, {
        credentials: "include",
    });

    if (!response.ok) {
        throw new Error(`Ошибка запроса: ${response.status}`);
    }

    return response.json();
}


function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, (symbol) => {
        const entities = {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#039;",
        };

        return entities[symbol];
    });
}


function normalizeText(value) {
    return String(value ?? "")
        .trim()
        .toLocaleLowerCase("ru-RU")
        .replace(/\s+/g, " ");
}


function getSkillName(skill) {
    if (typeof skill === "string") {
        return skill;
    }

    return skill?.name || "";
}


function getVacancySkills(vacancy) {
    if (!Array.isArray(vacancy.skills)) {
        return [];
    }

    return vacancy.skills
        .map(getSkillName)
        .filter(Boolean);
}


function formatNumber(value) {
    return new Intl.NumberFormat("ru-RU").format(value);
}


function formatDate(value) {
    if (!value) {
        return "";
    }

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return String(value);
    }

    return date.toLocaleDateString("ru-RU");
}


function getSalary(vacancy) {
    if (vacancy.salary_raw) {
        return vacancy.salary_raw;
    }

    const from = vacancy.salary_from;
    const to = vacancy.salary_to;
    const currency = vacancy.currency || "";

    if (from == null && to == null) {
        return "Зарплата не указана";
    }

    let result = "";

    if (from != null && to != null) {
        result = `${formatNumber(from)}–${formatNumber(to)}`;
    } else if (from != null) {
        result = `от ${formatNumber(from)}`;
    } else {
        result = `до ${formatNumber(to)}`;
    }

    return `${result} ${currency}`.trim();
}


function getWorkFormat(vacancy) {
    return vacancy.work_format || "Формат не указан";
}


function getVacancyId(vacancy) {
    return String(vacancy.id);
}


/* =========================================================
   ЛОКАЛЬНЫЕ ДАННЫЕ
   ========================================================= */

function loadLocalData() {
    try {
        const savedProfile = localStorage.getItem(PROFILE_KEY);

        if (savedProfile) {
            const parsed = JSON.parse(savedProfile);

            state.profile = {
                ...state.profile,
                ...parsed,
                skills: Array.isArray(parsed.skills)
                    ? parsed.skills
                    : [],
            };
        }
    } catch (error) {
        console.error("Не удалось загрузить профиль:", error);
    }

    try {
        const savedFavorites = localStorage.getItem(FAVORITES_KEY);

        if (savedFavorites) {
            const parsed = JSON.parse(savedFavorites);

            state.favorites = Array.isArray(parsed)
                ? parsed.map(String)
                : [];
        }
    } catch (error) {
        console.error("Не удалось загрузить избранное:", error);
    }

    updateFavoriteCount();
}


function saveProfile() {
    localStorage.setItem(
        PROFILE_KEY,
        JSON.stringify(state.profile)
    );
}


function saveFavorites() {
    localStorage.setItem(
        FAVORITES_KEY,
        JSON.stringify(state.favorites)
    );

    updateFavoriteCount();
}


function updateFavoriteCount() {
    const counter = document.getElementById("favoriteCount");

    if (counter) {
        counter.textContent = state.favorites.length;
    }
}


function isFavorite(vacancyId) {
    return state.favorites.includes(String(vacancyId));
}


function toggleFavorite(vacancyId) {
    const id = String(vacancyId);

    if (isFavorite(id)) {
        state.favorites = state.favorites.filter(
            (favoriteId) => favoriteId !== id
        );
    } else {
        state.favorites.push(id);
    }

    saveFavorites();

    renderVacancies();
    renderFavorites();
}


/* =========================================================
   ЗАГРУЗКА ВАКАНСИЙ
   ========================================================= */

async function loadVacancies() {
    try {
        const data = await fetchJSON(API.vacancies);

        state.vacancies = Array.isArray(data)
            ? data
            : (data.items || []);

        renderVacancies();
        renderFavorites();

    } catch (error) {
        console.error("Ошибка загрузки вакансий:", error);

        const vacanciesList = document.getElementById("vacanciesList");

        if (vacanciesList) {
            vacanciesList.innerHTML = `
                <p class="error-message">
                    Не удалось загрузить вакансии.
                    Проверь подключение к серверу.
                </p>
            `;
        }

        const favoritesList = document.getElementById("favoritesList");

        if (favoritesList) {
            favoritesList.innerHTML = `
                <p class="error-message">
                    Не удалось загрузить данные избранного.
                </p>
            `;
        }
    }
}


/* =========================================================
   ЗАГРУЗКА НАВЫКОВ ИЗ ПРОФИЛЯ
   ========================================================= */

async function loadProfileSkillsForMatching() {
    try {
        const response = await fetch(`${API_BASE_URL}/profile-data`, {
            method: "GET",
            credentials: "include",
        });

        if (!response.ok) {
            return;
        }

        const data = await response.json();

        state.profile.skills = (data.skills || [])
            .map(getSkillName)
            .filter(Boolean);

        saveProfile();

        renderVacancies();
        renderFavorites();

    } catch (error) {
        console.error(
            "Не удалось загрузить навыки профиля:",
            error
        );
    }
}


/* =========================================================
   РАСЧЁТ СОВПАДЕНИЯ С ВАКАНСИЕЙ
   ========================================================= */

function getMatch(vacancy) {
    const profileSkills = state.profile.skills || [];
    const vacancySkills = getVacancySkills(vacancy);

    if (!profileSkills.length || !vacancySkills.length) {
        return null;
    }

    const normalizedProfileSkills = new Set(
        profileSkills.map(normalizeText)
    );

    const matchedCount = vacancySkills.filter((skill) =>
        normalizedProfileSkills.has(normalizeText(skill))
    ).length;

    return Math.round(
        (matchedCount / vacancySkills.length) * 100
    );
}


/* =========================================================
   СОРТИРОВКА ВАКАНСИЙ
   ========================================================= */

function getVacancySalaryValue(vacancy) {
    const from = vacancy.salary_from;
    const to = vacancy.salary_to;

    if (from != null && to != null) {
        return (Number(from) + Number(to)) / 2;
    }

    if (from != null) {
        return Number(from);
    }

    if (to != null) {
        return Number(to);
    }

    return null;
}


function getVacancyDateValue(vacancy) {
    if (!vacancy.published_at) {
        return 0;
    }

    const timestamp = new Date(vacancy.published_at).getTime();

    return Number.isNaN(timestamp) ? 0 : timestamp;
}


function sortVacancies(vacancies) {
    const result = [...vacancies];

    if (state.sort === "match") {
        result.sort((a, b) => {
            const matchA = getMatch(a);
            const matchB = getMatch(b);

            return (matchB ?? -1) - (matchA ?? -1);
        });
    }

    if (state.sort === "salary") {
        result.sort((a, b) => {
            const salaryA = getVacancySalaryValue(a);
            const salaryB = getVacancySalaryValue(b);

            if (salaryA == null) return 1;
            if (salaryB == null) return -1;

            return salaryB - salaryA;
        });
    }

    if (state.sort === "salary-asc") {
        result.sort((a, b) => {
            const salaryA = getVacancySalaryValue(a);
            const salaryB = getVacancySalaryValue(b);

            if (salaryA == null) return 1;
            if (salaryB == null) return -1;

            return salaryA - salaryB;
        });
    }

    if (state.sort === "date") {
        result.sort((a, b) =>
            getVacancyDateValue(b) - getVacancyDateValue(a)
        );
    }

    return result;
}


/* =========================================================
   КАРТОЧКА ВАКАНСИИ
   ========================================================= */

function renderVacancyCard(vacancy) {
    const id = getVacancyId(vacancy);
    const favorite = isFavorite(id);
    const match = getMatch(vacancy);

    const skills = getVacancySkills(vacancy);

    const skillsHTML = skills.length
        ? skills.slice(0, 6).map((skill) => `
            <span class="skill-tag">${escapeHTML(skill)}</span>
        `).join("")
        : `<span class="muted-text">Навыки не указаны</span>`;

    const matchHTML = match === null
        ? ""
        : `
            <div class="match-score">
                <span>Совпадение с профилем</span>
                <strong>${match}%</strong>
            </div>
        `;

    const linkHTML = vacancy.link
        ? `
            <a
                href="${escapeHTML(vacancy.link)}"
                class="btn btn-secondary"
                target="_blank"
                rel="noopener noreferrer"
            >
                Открыть вакансию
            </a>
        `
        : "";

    return `
        <article class="vacancy-card" data-vacancy-id="${escapeHTML(id)}">
            <div class="vacancy-card-top">
                <span class="vacancy-source">
                    ${escapeHTML(vacancy.source || "Вакансия")}
                </span>

                <button
                    type="button"
                    class="favorite-button ${favorite ? "is-favorite" : ""}"
                    data-action="favorite"
                    data-id="${escapeHTML(id)}"
                    aria-label="${favorite ? "Удалить из избранного" : "Добавить в избранное"}"
                    title="${favorite ? "Удалить из избранного" : "Добавить в избранное"}"
                >
                    ${favorite ? "♥" : "♡"}
                </button>
            </div>

            <h3 class="vacancy-title">
                ${escapeHTML(vacancy.title)}
            </h3>

            <p class="vacancy-company">
                ${escapeHTML(vacancy.company)}
            </p>

            <div class="vacancy-salary">
                ${escapeHTML(getSalary(vacancy))}
            </div>

            <div class="vacancy-meta">
                <span>${escapeHTML(getWorkFormat(vacancy))}</span>
                ${vacancy.published_at
                    ? `<span>${escapeHTML(formatDate(vacancy.published_at))}</span>`
                    : ""}
            </div>

            ${matchHTML}

            <div class="vacancy-skills">
                ${skillsHTML}
            </div>

            <div class="vacancy-actions">
                <button
                    type="button"
                    class="btn btn-primary"
                    data-action="details"
                    data-id="${escapeHTML(id)}"
                >
                    Подробнее
                </button>

                ${linkHTML}
            </div>
        </article>
    `;
}


/* =========================================================
   ФИЛЬТРАЦИЯ И ОТОБРАЖЕНИЕ ВАКАНСИЙ
   ========================================================= */

function getFilteredVacancies() {
    let vacancies = [...state.vacancies];

    if (state.search) {
        const query = normalizeText(state.search);

        vacancies = vacancies.filter((vacancy) => {
            return (
                normalizeText(vacancy.title).includes(query) ||
                normalizeText(vacancy.company).includes(query)
            );
        });
    }

    if (state.companyFilter) {
        const company = normalizeText(state.companyFilter);

        vacancies = vacancies.filter((vacancy) =>
            normalizeText(vacancy.company).includes(company)
        );
    }

    if (state.salaryFilter) {
        const minimumSalary = Number(state.salaryFilter);

        vacancies = vacancies.filter((vacancy) => {
            const from = vacancy.salary_from;
            const to = vacancy.salary_to;

            if (from != null) {
                return from >= minimumSalary ||
                    (to != null && to >= minimumSalary);
            }

            return to != null && to >= minimumSalary;
        });
    }

    return sortVacancies(vacancies);
}


function renderVacancies() {
    const list = document.getElementById("vacanciesList");

    if (!list) {
        return;
    }

    const vacancies = getFilteredVacancies();

    const count = document.getElementById("vacanciesCount");
    const empty = document.getElementById("vacanciesEmpty");

    if (count) {
        count.textContent = `Найдено вакансий: ${vacancies.length}`;
    }

    if (empty) {
        empty.hidden = vacancies.length !== 0;
    }

    if (!vacancies.length) {
        list.innerHTML = "";
        return;
    }

    list.innerHTML = vacancies
        .map(renderVacancyCard)
        .join("");
}


/* =========================================================
   ПОДРОБНАЯ ИНФОРМАЦИЯ О ВАКАНСИИ
   ========================================================= */


function openVacancyModal(vacancyId) {
    const vacancy = state.vacancies.find(
        (item) => String(item.id) === String(vacancyId)
    ) || state.favoritesData?.find(
        (item) => String(item.id) === String(vacancyId)
    );

    if (!vacancy) {
        console.error("Вакансия не найдена:", vacancyId);
        return;
    }

    const modal = document.getElementById("vacancyModal");
    const content = document.getElementById("vacancyModalContent");

    if (!modal || !content) {
        return;
    }

    // Преобразуем HTML-описание источника в безопасный обычный текст.
    function cleanText(value) {
        if (!value) return "";

        return String(value)
            .replace(/<br\s*\/?>/gi, "\n")
            .replace(/<\/(p|div|li|h[1-6])>/gi, "\n")
            .replace(/<[^>]*>/g, " ")
            .replace(/&nbsp;/gi, " ")
            .replace(/&amp;/gi, "&")
            .replace(/&quot;/gi, '"')
            .replace(/&#39;|&#039;/gi, "'")
            .replace(/&lt;/gi, "<")
            .replace(/&gt;/gi, ">")
            .replace(/[ \t]+/g, " ")
            .replace(/\n\s*\n+/g, "\n\n")
            .trim();
    }

    function infoRow(label, value) {
        if (value === null || value === undefined || value === "") {
            return "";
        }

        return `
            <div class="modal-info-row">
                <strong>${escapeHTML(label)}:</strong>
                <span>${escapeHTML(value)}</span>
            </div>
        `;
    }

    const skills = getVacancySkills(vacancy);

    const skillsHTML = skills.length
        ? skills.map((skill) => `
            <span class="skill-tag">${escapeHTML(skill)}</span>
        `).join("")
        : "<p>Навыки не указаны.</p>";

    const match = getMatch(vacancy);

    const description = cleanText(
        vacancy.description ||
        vacancy.snippet ||
        vacancy.text ||
        ""
    );

    const requirements = cleanText(
        vacancy.requirements || ""
    );

    const responsibilities = cleanText(
        vacancy.responsibilities || ""
    );

    content.innerHTML = `
        <span class="section-label">ИНФОРМАЦИЯ О ВАКАНСИИ</span>

        <h2>${escapeHTML(vacancy.title || "Вакансия")}</h2>

        <p class="vacancy-company">
            ${escapeHTML(vacancy.company || "Компания не указана")}
        </p>

        ${infoRow("Зарплата", getSalary(vacancy))}
        ${infoRow("Формат работы", getWorkFormat(vacancy))}
        ${infoRow("Источник", vacancy.source || "Не указан")}
        ${infoRow("Опыт работы", vacancy.experience)}
        ${infoRow("Тип занятости", vacancy.employment)}
        ${infoRow("График работы", vacancy.schedule)}
        ${infoRow("Местоположение", vacancy.address || vacancy.area)}

        ${vacancy.published_at
            ? infoRow("Дата публикации", formatDate(vacancy.published_at))
            : ""}

        ${match !== null
            ? infoRow("Совпадение с навыками профиля", `${match}%`)
            : ""}

        ${description ? `
            <section class="vacancy-modal-section">
                <h3>Описание вакансии</h3>
                <p>${escapeHTML(description).replace(/\n/g, "<br>")}</p>
            </section>
        ` : ""}

        ${requirements ? `
            <section class="vacancy-modal-section">
                <h3>Требования</h3>
                <p>${escapeHTML(requirements).replace(/\n/g, "<br>")}</p>
            </section>
        ` : ""}

        ${responsibilities ? `
            <section class="vacancy-modal-section">
                <h3>Обязанности</h3>
                <p>${escapeHTML(responsibilities).replace(/\n/g, "<br>")}</p>
            </section>
        ` : ""}

        <section class="vacancy-modal-section">
            <h3>Навыки</h3>
            <div class="vacancy-skills">${skillsHTML}</div>
        </section>

        <div class="modal-actions">
            <button
                type="button"
                class="btn btn-primary"
                data-action="favorite"
                data-id="${escapeHTML(vacancy.id)}"
            >
                ${isFavorite(vacancy.id)
                    ? "Удалить из избранного"
                    : "Добавить в избранное"}
            </button>

            ${vacancy.link ? `
                <a
                    href="${escapeHTML(vacancy.link)}"
                    class="btn btn-secondary"
                    target="_blank"
                    rel="noopener noreferrer"
                >
                    Перейти к вакансии
                </a>
            ` : ""}
        </div>
    `;

    modal.hidden = false;
    modal.classList.add("is-open");
}



function closeVacancyModal() {
    const modal = document.getElementById("vacancyModal");

    if (modal) {
        modal.hidden = true;
        modal.classList.remove("is-open");
    }
}


/* =========================================================
   ИЗБРАННОЕ
   ========================================================= */

function renderFavorites() {
    const list = document.getElementById("favoritesList");

    if (!list) {
        return;
    }

    const favoriteVacancies = state.vacancies.filter(
        (vacancy) => isFavorite(vacancy.id)
    );

    const count = document.getElementById("favoritesCount");
    const empty = document.getElementById("favoritesEmpty");

    if (count) {
        count.textContent = `Сохранено вакансий: ${favoriteVacancies.length}`;
    }

    if (empty) {
        empty.hidden = favoriteVacancies.length !== 0;
    }

    if (!favoriteVacancies.length) {
        list.innerHTML = "";
        return;
    }

    list.innerHTML = favoriteVacancies
        .map(renderVacancyCard)
        .join("");
}


/* =========================================================
   ОБРАБОТЧИКИ КАРТОЧЕК
   ========================================================= */

function handleVacancyListClick(event) {
    const button = event.target.closest("[data-action]");

    if (!button) {
        return;
    }

    const action = button.dataset.action;
    const id = button.dataset.id;

    if (action === "favorite") {
        toggleFavorite(id);
    }

    if (action === "details") {
        openVacancyModal(id);
    }
}


/* =========================================================
   ФИЛЬТРЫ И СОРТИРОВКА ВАКАНСИЙ
   ========================================================= */

function initVacancyFilters() {
    const search = document.getElementById("vacancySearch");
    const company = document.getElementById("companyFilter");
    const salary = document.getElementById("salaryFilter");

    const apply = document.getElementById("applyFilters");
    const clear = document.getElementById("clearFilters");
    const sort = document.getElementById("vacancySort");

    if (search) {
        search.addEventListener("input", () => {
            state.search = search.value;
            renderVacancies();
        });
    }

    if (sort) {
        sort.value = state.sort;

        sort.addEventListener("change", () => {
            state.sort = sort.value;
            renderVacancies();
        });
    }

    if (apply) {
        apply.addEventListener("click", () => {
            state.companyFilter = company?.value.trim() || "";
            state.salaryFilter = salary?.value.trim() || "";

            renderVacancies();
        });
    }

    if (clear) {
        clear.addEventListener("click", () => {
            if (search) search.value = "";
            if (company) company.value = "";
            if (salary) salary.value = "";

            state.search = "";
            state.companyFilter = "";
            state.salaryFilter = "";

            state.sort = "match";

            if (sort) {
                sort.value = "match";
            }

            renderVacancies();
        });
    }
}


/* =========================================================
   ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ
   ========================================================= */

function updateProfileDisplayName() {
    const displayName = document.getElementById("profileDisplayName");

    if (!displayName) {
        return;
    }

    displayName.textContent =
        state.profile.name.trim() || "Мой профиль";
}


function fillProfileForm() {
    const name = document.getElementById("profileName");
    const lastName = document.getElementById("profileLastName");
    const email = document.getElementById("profileEmail");
    const role = document.getElementById("profileRole");
    const format = document.getElementById("profileFormat");

    if (name) name.value = state.profile.name || "";
    if (lastName) lastName.value = state.profile.lastName || "";
    if (email) email.value = state.profile.email || "";
    if (role) role.value = state.profile.role || "";
    if (format) format.value = state.profile.format || "";

    renderProfileSkills();
    updateProfileDisplayName();
}


/*
   Сервер — главный источник данных профиля.
   localStorage используется только как локальный кэш.
*/

async function loadProfileFromServer() {
    const message = document.getElementById("profileMessage");

    try {
        const authResponse = await fetch(`${API_BASE_URL}/auth/me`, {
            method: "GET",
            credentials: "include",
        });

        const authData = await authResponse.json();

        if (!authResponse.ok) {
            throw new Error(
                authData.detail || "Не удалось проверить авторизацию."
            );
        }

        if (!authData.authenticated) {
            if (message) {
                message.textContent = "Войди в аккаунт, чтобы заполнить профиль.";
            }

            return;
        }

        const response = await fetch(`${API_BASE_URL}/profile-data`, {
            method: "GET",
            credentials: "include",
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(
                data.detail || "Не удалось загрузить профиль из базы данных."
            );
        }

        const user = data.user || {};

        state.profile.name = user.first_name || "";
        state.profile.lastName = user.last_name || "";
        state.profile.email = user.email || "";
        state.profile.format = user.work_format || "";

        state.profile.role = (data.professions || [])
            .map((item) => item.name)
            .filter(Boolean)
            .join(", ");

        state.profile.skills = (data.skills || [])
            .map((item) => item.name)
            .filter(Boolean);

        saveProfile();
        fillProfileForm();

        if (message) {
            message.textContent = "";
        }

    } catch (error) {
        console.error("Ошибка загрузки профиля:", error);

        if (message) {
            message.textContent = error.message;
        }
    }
}


function renderProfileSkills() {
    const container = document.getElementById("profileSkills");

    if (!container) {
        return;
    }

    container.innerHTML = state.profile.skills.map((skill) => `
        <button
            type="button"
            class="selected-skill-chip"
            data-remove-profile-skill="${escapeHTML(skill)}"
        >
            ${escapeHTML(skill)} <span>×</span>
        </button>
    `).join("");

    container.querySelectorAll("[data-remove-profile-skill]").forEach((button) => {
        button.addEventListener("click", () => {
            const skill = button.dataset.removeProfileSkill;

            state.profile.skills = state.profile.skills.filter(
                (item) => item !== skill
            );

            saveProfile();
            renderProfileSkills();
        });
    });
}


function addProfileSkill(skill) {
    const normalized = normalizeText(skill);

    if (!normalized) {
        return;
    }

    const exists = state.profile.skills.some(
        (item) => normalizeText(item) === normalized
    );

    if (!exists) {
        state.profile.skills.push(skill.trim());
        saveProfile();
        renderProfileSkills();
    }

    const input = document.getElementById("profileSkillInput");
    const suggestions = document.getElementById("skillSuggestions");

    if (input) input.value = "";

    if (suggestions) {
        suggestions.innerHTML = "";
        suggestions.hidden = true;
    }
}


async function searchProfileSkills(query) {
    const suggestions = document.getElementById("skillSuggestions");

    if (!suggestions) {
        return;
    }

    if (!query.trim()) {
        suggestions.hidden = true;
        suggestions.innerHTML = "";
        return;
    }

    try {
        const url = `${API.skills}?q=${encodeURIComponent(query)}&limit=20`;
        const data = await fetchJSON(url);

        const skills = data.items || [];

        if (!skills.length) {
            suggestions.innerHTML = `
                <div class="suggestion-empty">
                    Навыки не найдены
                </div>
            `;
            suggestions.hidden = false;
            return;
        }

        suggestions.innerHTML = skills.map((skill) => `
            <button
                type="button"
                class="skill-suggestion"
                data-skill-name="${escapeHTML(skill.name)}"
            >
                ${escapeHTML(skill.name)}
            </button>
        `).join("");

        suggestions.hidden = false;

        suggestions.querySelectorAll("[data-skill-name]").forEach((button) => {
            button.addEventListener("click", () => {
                addProfileSkill(button.dataset.skillName);
            });
        });

    } catch (error) {
        console.error("Ошибка поиска навыков:", error);
    }
}


/* =========================================================
   СОХРАНЕНИЕ ПРОФИЛЯ В SQLITE
   ========================================================= */

async function saveProfileToServer() {
    const message = document.getElementById("profileMessage");

    const professions = state.profile.role
        .split(/[,;\n]/)
        .map((item) => item.trim())
        .filter(Boolean);

    const payload = {
        first_name: state.profile.name,
        last_name: state.profile.lastName,
        work_format: state.profile.format,
        professions: professions,
        skills: state.profile.skills,
    };

    try {
        const response = await fetch(`${API_BASE_URL}/profile-data`, {
            method: "PUT",
            credentials: "include",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify(payload),
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.detail || result.message || "Не удалось сохранить профиль."
            );
        }

        if (result.success === false) {
            throw new Error(
                result.message || "Сервер не сохранил профиль."
            );
        }

        saveProfile();
        updateProfileDisplayName();

        if (message) {
            message.textContent =
                result.message || "Профиль успешно сохранён!";
        }

        return true;

    } catch (error) {
        console.error("Ошибка сохранения профиля:", error);

        if (message) {
            message.textContent = error.message;
        }

        return false;
    }
}


/* =========================================================
   ИНИЦИАЛИЗАЦИЯ ПРОФИЛЯ
   ========================================================= */

function initProfile() {
    const form = document.getElementById("profileForm");
    const skillInput = document.getElementById("profileSkillInput");

    if (!form) {
        return;
    }

    fillProfileForm();

    loadProfileFromServer();

    const nameInput = document.getElementById("profileName");

    if (nameInput) {
        nameInput.addEventListener("input", () => {
            state.profile.name = nameInput.value;
            updateProfileDisplayName();
        });
    }

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        const button = form.querySelector('button[type="submit"]');

        state.profile.name =
            document.getElementById("profileName")?.value.trim() || "";

        state.profile.lastName =
            document.getElementById("profileLastName")?.value.trim() || "";

        state.profile.role =
            document.getElementById("profileRole")?.value.trim() || "";

        state.profile.format =
            document.getElementById("profileFormat")?.value || "";

        updateProfileDisplayName();

        if (button) {
            button.disabled = true;
            button.textContent = "Сохраняем...";
        }

        const saved = await saveProfileToServer();

        if (button) {
            button.disabled = false;
            button.textContent = "Сохранить изменения";
        }

        if (!saved) {
            return;
        }
    });

    if (skillInput) {
        let searchTimeout;

        skillInput.addEventListener("input", () => {
            clearTimeout(searchTimeout);

            searchTimeout = setTimeout(() => {
                searchProfileSkills(skillInput.value);
            }, 250);
        });

        skillInput.addEventListener("keydown", (event) => {
            if (event.key === "Enter") {
                event.preventDefault();

                const firstSuggestion = document.querySelector(
                    ".skill-suggestion"
                );

                if (firstSuggestion) {
                    addProfileSkill(firstSuggestion.dataset.skillName);
                }
            }
        });
    }
}


/* =========================================================
   КОМПАНИИ
   ========================================================= */


function renderCompanyCard(company, index = null) {
    const name = company.name || "Компания";

    const initials = name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((word) => word[0] || "")
        .join("")
        .toUpperCase();

    const isTop = index !== null;

    const rankHTML = isTop
        ? `
            <span class="company-rank">
                <span class="rank-number">${index + 1}</span>
                <span>Место в рейтинге</span>
            </span>
        `
        : "";

    const websiteHTML = company.website
        ? `
            <a
                href="${escapeHTML(company.website)}"
                target="_blank"
                rel="noopener noreferrer"
                class="company-website"
            >
                <span>Перейти на сайт</span>
                <span class="company-website-arrow">↗</span>
            </a>
        `
        : `
            <span class="company-no-website">
                Сайт не указан
            </span>
        `;

    return `
        <article class="company-card ${isTop ? "company-card-top" : ""}">

            <div class="company-card-header">
                <div class="company-icon">
                    ${escapeHTML(initials)}
                </div>

                ${rankHTML}
            </div>

            <div class="company-card-content">
                <span class="company-card-label">
                    ${isTop ? "ПОПУЛЯРНЫЙ РАБОТОДАТЕЛЬ" : "РАБОТОДАТЕЛЬ"}
                </span>

                <h3>${escapeHTML(name)}</h3>

                <p class="company-description">
                    ${escapeHTML(
                        company.description ||
                        "Компания размещает вакансии и приглашает специалистов."
                    )}
                </p>
            </div>

            <div class="company-card-footer">
                <div class="company-vacancies-count">
                    <div class="company-vacancies-icon">▤</div>
                    <div>
                        <strong>
                            ${formatNumber(company.vacancies_count || 0)}
                        </strong>
                        <span>активных вакансий</span>
                    </div>
                </div>

                ${websiteHTML}
            </div>

        </article>
    `;
}

async function loadCompanies() {
    const list = document.getElementById("companiesList");

    if (!list) {
        return;
    }

    try {
        const data = await fetchJSON(API.companies);

        state.companies = data.items || [];

        renderCompanies();

    } catch (error) {
        console.error("Ошибка загрузки компаний:", error);

        list.innerHTML = `
            <p class="error-message">
                Не удалось загрузить список компаний.
            </p>
        `;
    }
}


function renderCompanies() {
    const list = document.getElementById("companiesList");

    if (!list) {
        return;
    }

    const search = normalizeText(
        document.getElementById("companySearch")?.value || ""
    );

    const companies = state.companies.filter((company) =>
        normalizeText(company.name).includes(search)
    );

    const count = document.getElementById("companiesCount");
    const empty = document.getElementById("companiesEmpty");

    if (count) {
        count.textContent = `Всего компаний: ${companies.length}`;
    }

    if (empty) {
        empty.hidden = companies.length !== 0;
    }

    list.innerHTML = companies.length
        ? companies.map((company) => renderCompanyCard(company)).join("")
        : "";
}


function initCompanySearch() {
    const input = document.getElementById("companySearch");

    if (input) {
        input.addEventListener("input", renderCompanies);
    }
}


async function loadTopCompanies() {
    const list = document.getElementById("topCompaniesList");

    if (!list) {
        return;
    }

    try {
        const data = await fetchJSON(API.topCompanies);

        state.topCompanies = data.items || [];

        const empty = document.getElementById("topCompaniesEmpty");

        if (empty) {
            empty.hidden = state.topCompanies.length !== 0;
        }

        list.innerHTML = state.topCompanies.length
            ? state.topCompanies
                .map((company, index) => renderCompanyCard(company, index))
                .join("")
            : "";

    } catch (error) {
        console.error("Ошибка загрузки рейтинга компаний:", error);

        list.innerHTML = `
            <p class="error-message">
                Не удалось загрузить рейтинг компаний.
            </p>
        `;
    }
}


/* =========================================================
   ГЛАВНАЯ СТРАНИЦА: СТАТИСТИКА
   ========================================================= */

async function loadOverviewStats() {
    const vacancies = document.getElementById("statVacancies");

    if (!vacancies) {
        return;
    }

    try {
        const stats = await fetchJSON(API.stats);

        const companies = document.getElementById("statCompanies");
        const skills = document.getElementById("statSkills");

        vacancies.textContent = formatNumber(stats.vacancies || 0);

        if (companies) {
            companies.textContent = formatNumber(stats.companies || 0);
        }

        if (skills) {
            skills.textContent = formatNumber(stats.skills || 0);
        }

    } catch (error) {
        console.error("Ошибка загрузки статистики:", error);

        vacancies.textContent = "—";
    }
}


/* =========================================================
   ИНИЦИАЛИЗАЦИЯ
   ========================================================= */

function init() {
    loadLocalData();

    const vacanciesList = document.getElementById("vacanciesList");
    const favoritesList = document.getElementById("favoritesList");

    if (vacanciesList || favoritesList) {
        loadVacancies();
        loadProfileSkillsForMatching();
    }

    if (vacanciesList) {
        initVacancyFilters();

        vacanciesList.addEventListener(
            "click",
            handleVacancyListClick
        );
    }

    if (favoritesList) {
        favoritesList.addEventListener(
            "click",
            handleVacancyListClick
        );
    }

    if (document.getElementById("vacancyModal")) {
        document.getElementById("closeVacancyModal")
            ?.addEventListener("click", closeVacancyModal);

        document.getElementById("vacancyModal")
            ?.addEventListener("click", (event) => {
                if (event.target.id === "vacancyModal") {
                    closeVacancyModal();
                }
            });

        document.getElementById("vacancyModalContent")
            ?.addEventListener("click", (event) => {
                const button = event.target.closest('[data-action="favorite"]');

                if (button) {
                    toggleFavorite(button.dataset.id);

                    const vacancy = state.vacancies.find(
                        (item) => String(item.id) === String(button.dataset.id)
                    );

                    if (vacancy) {
                        openVacancyModal(vacancy.id);
                    }
                }
            });
    }

    initProfile();

    if (document.getElementById("companiesList")) {
        loadCompanies();
        initCompanySearch();
    }

    if (document.getElementById("topCompaniesList")) {
        loadTopCompanies();
    }

    loadOverviewStats();
}


document.addEventListener("DOMContentLoaded", init);
