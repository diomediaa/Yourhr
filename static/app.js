/* YourHR frontend. The backend API is read-only from this client. */
(() => {
  "use strict";

  // When opened with VS Code Live Server, the page runs on port 5500 and the API on 8000.
  // You may override this value before app.js loads with window.YOURHR_API_URL.
  const API_BASE_URL = (window.YOURHR_API_URL || (
    location.hostname === "127.0.0.1" || location.hostname === "localhost"
      ? (location.port === "8000" ? location.origin : "http://127.0.0.1:8000")
      : ""
  )).replace(/\/$/, "");

  const API_VACANCIES_URL = `${API_BASE_URL}/vacancies`;
  const CSV_FALLBACK_URL = "../vacancies.csv";
  const STORAGE = {
    profile: "yourhr.profile.v1",
    favorites: "yourhr.favorites.v1"
  };
  const PAGE_SIZE = 12;

  const state = {
    allVacancies: [],
    visibleVacancies: [],
    companies: [],
    favorites: (() => {
      const saved = readStorage(STORAGE.favorites, []);
      return Array.isArray(saved) ? saved.map(String) : [];
    })(),
    profile: (() => {
      const saved = readStorage(STORAGE.profile, {});
      const profile = saved && typeof saved === "object" ? saved : {};
      return {
        name: "", email: "", role: "", format: "Не важно", skills: [],
        ...profile,
        skills: Array.isArray(profile.skills) ? profile.skills : []
      };
    })(),
    source: "loading",
    currentView: "vacancies",
    selectedVacancy: null,
    shownCount: PAGE_SIZE,
    apiError: "",
    salaryStats: null
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  function readStorage(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (error) {
      console.warn(`YourHR: не удалось прочитать ${key}`, error);
      return fallback;
    }
  }

  function writeStorage(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
      return true;
    } catch (error) {
      console.warn(`YourHR: не удалось сохранить ${key}`, error);
      showToast("Браузер не разрешил сохранить данные локально.");
      return false;
    }
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
  }

  function normalizeText(value) {
    return String(value ?? "").toLocaleLowerCase("ru-RU").replace(/ё/g, "е").trim();
  }

  function vacancyKey(vacancy) {
    return String(vacancy.id || vacancy.link || `${vacancy.title}|${vacancy.company}`);
  }

  function normalizeVacancy(raw) {
    const link = String(raw.link || raw.url || raw.source_url || "").trim();
    const idFromLink = link.match(/\/vacancy\/(\d+)/)?.[1];
    const skills = Array.isArray(raw.skills)
      ? raw.skills.map(item => String(item).trim()).filter(Boolean)
      : typeof raw.skills === "string"
        ? raw.skills.split(/[,;|]/).map(item => item.trim()).filter(Boolean)
        : [];

    return {
      id: raw.id ?? idFromLink ?? null,
      title: String(raw.title || raw.name || "Вакансия без названия").trim(),
      company: String(raw.company || raw.employer || "Компания не указана").trim(),
      salaryFrom: numberOrNull(raw.salary_from ?? raw.salaryFrom),
      salaryTo: numberOrNull(raw.salary_to ?? raw.salaryTo),
      salaryRaw: String(raw.salary_raw || raw.salary || "").trim(),
      link,
      skills,
      description: String(raw.description || raw.snippet || "").trim(),
      workFormat: String(raw.work_format || raw.format || "").trim(),
      publishedAt: String(raw.published_at || raw.publishedAt || "").trim(),
      location: String(raw.location || raw.area || "").trim()
    };
  }

  function numberOrNull(value) {
    if (value === null || value === undefined || value === "") return null;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function parseSalaryNumber(vacancy) {
    if (vacancy.salaryFrom !== null) return vacancy.salaryFrom;
    if (vacancy.salaryTo !== null) return vacancy.salaryTo;
    const match = String(vacancy.salaryRaw || "").replace(/[\u00a0\u202f]/g, " ").match(/[\d ]+/);
    return match ? Number(match[0].replace(/\s/g, "")) || 0 : 0;
  }

  function formatSalary(vacancy) {
    if (vacancy.salaryRaw && !/зарплата не указана/i.test(vacancy.salaryRaw)) {
      return vacancy.salaryRaw.replace(/\s+/g, " ");
    }
    const from = vacancy.salaryFrom;
    const to = vacancy.salaryTo;
    const format = number => new Intl.NumberFormat("ru-RU").format(number);
    if (from !== null && to !== null) return `${format(from)}–${format(to)} ₽`;
    if (from !== null) return `от ${format(from)} ₽`;
    if (to !== null) return `до ${format(to)} ₽`;
    return "Зарплата не указана";
  }

  function safeExternalUrl(url) {
    try {
      const parsed = new URL(url);
      return ["http:", "https:"].includes(parsed.protocol) ? parsed.href : "";
    } catch (_) {
      return "";
    }
  }

  function parseCsv(text) {
    const source = String(text || "").replace(/^\uFEFF/, "");
    const firstLine = source.split(/\r?\n/, 1)[0] || "";
    const commaCount = (firstLine.match(/,/g) || []).length;
    const semicolonCount = (firstLine.match(/;/g) || []).length;
    const delimiter = semicolonCount > commaCount ? ";" : ",";
    const rows = [];
    let row = [];
    let field = "";
    let quoted = false;

    for (let i = 0; i < source.length; i += 1) {
      const char = source[i];
      if (char === '"') {
        if (quoted && source[i + 1] === '"') {
          field += '"';
          i += 1;
        } else {
          quoted = !quoted;
        }
      } else if (char === delimiter && !quoted) {
        row.push(field);
        field = "";
      } else if ((char === "\n" || char === "\r") && !quoted) {
        if (char === "\r" && source[i + 1] === "\n") i += 1;
        row.push(field);
        if (row.some(value => value.trim() !== "")) rows.push(row);
        row = [];
        field = "";
      } else {
        field += char;
      }
    }
    row.push(field);
    if (row.some(value => value.trim() !== "")) rows.push(row);
    if (rows.length < 2) return [];

    const headers = rows[0].map(value => value.trim());
    return rows.slice(1).map(values => {
      const record = {};
      headers.forEach((header, index) => { record[header] = values[index] ?? ""; });
      return record;
    });
  }

  function csvToVacancies(rows) {
    const seen = new Set();
    return rows.map(row => normalizeVacancy({
      title: row["Название"] || row.title || row["Вакансия"],
      company: row["Компания"] || row.company,
      salary_raw: row["Зарплата"] || row.salary,
      link: row["Ссылка"] || row.link,
      work_format: row["Формат работы"] || row["Удалённая работа"] || ""
    })).filter(vacancy => {
      if (!vacancy.title) return false;
      const key = vacancy.link ? vacancy.link.split("?")[0] : `${vacancy.title}|${vacancy.company}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }

  async function fetchWithTimeout(url, options = {}, timeoutMs = 10000) {
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await fetch(url, { ...options, signal: controller.signal });
    } finally {
      window.clearTimeout(timeoutId);
    }
  }

  async function loadVacancies() {
    setSourceState("loading");
    renderLoading();
    state.apiError = "";

    try {
      const response = await fetchWithTimeout(`${API_VACANCIES_URL}?limit=500&offset=0`, {
        headers: { Accept: "application/json" }
      });
      if (!response.ok) throw new Error(`API вернул статус ${response.status}`);
      const payload = await response.json();
      const records = Array.isArray(payload) ? payload : (payload.items || payload.vacancies || []);
      if (!Array.isArray(records)) throw new Error("API вернул данные в неизвестном формате");
      state.allVacancies = records.map(normalizeVacancy).filter(vacancy => vacancy.title);
      state.source = "api";
      if (state.allVacancies.length === 0) {
        state.apiError = "API доступен, но список вакансий пуст. Для демонстрации попробуем открыть приложенный CSV.";
        await loadCsvFallback();
      }
    } catch (error) {
      state.apiError = error.name === "AbortError" ? "API не ответил в течение 10 секунд." : error.message;
      const loaded = await loadCsvFallback();
      if (!loaded) state.source = "error";
    }

    updateStats();
    loadSalaryStats();
    updateCompanyFilter();
    updateFavoriteCount();
    renderAll();
    updateSourceUi();
  }

  async function loadCsvFallback() {
    try {
      const response = await fetchWithTimeout(CSV_FALLBACK_URL, {}, 7000);
      if (!response.ok) throw new Error(`CSV не найден (${response.status})`);
      const text = await response.text();
      const rows = parseCsv(text);
      state.allVacancies = csvToVacancies(rows);
      if (!state.allVacancies.length) throw new Error("CSV не содержит строк с вакансиями");
      state.source = "csv";
      return true;
    } catch (error) {
      console.warn("YourHR: резервная загрузка CSV не удалась", error);
      state.allVacancies = [];
      return false;
    }
  }

  function setSourceState(mode) {
    state.source = mode;
    updateSourceUi();
  }

  function updateSourceUi() {
    const indicator = $("#sourceIndicator");
    const label = $("#sourceLabel");
    const description = $("#sourceDescription");
    const notice = $("#dataNotice");
    indicator.className = "source-indicator";

    if (state.source === "loading") {
      label.textContent = "Загрузка данных";
      description.textContent = "Проверяем подключение к API";
      notice.hidden = true;
      return;
    }
    if (state.source === "api") {
      indicator.classList.add("online");
      label.textContent = "API подключён";
      description.textContent = "Данные получены с сервера";
      if (state.apiError) {
        notice.textContent = state.apiError;
        notice.className = "notice notice-info";
        notice.hidden = false;
      } else {
        notice.hidden = true;
      }
      return;
    }
    if (state.source === "csv") {
      indicator.classList.add("demo");
      label.textContent = "Демо-режим";
      description.textContent = "Загружен приложенный CSV-файл";
      notice.textContent = `Показываются данные из примера vacancies.csv. API пока недоступен: ${state.apiError || "нет ответа"}. Для получения актуальных вакансий запусти backend и подключи CORS.`;
      notice.className = "notice notice-warning";
      notice.hidden = false;
      return;
    }
    label.textContent = "Нет данных";
    description.textContent = "Не удалось загрузить вакансии";
    notice.textContent = `Не удалось получить вакансии ни из API, ни из CSV. ${state.apiError || "Проверь запуск локального сервера."}`;
    notice.className = "notice notice-warning";
    notice.hidden = false;
  }

  async function loadSalaryStats() {
    if (state.source !== "api") { state.salaryStats = null; renderSalaryStats(); return; }
    try {
      const response = await fetchWithTimeout(`${API_BASE_URL}/stats/salary`, { headers: { Accept: "application/json" } }, 7000);
      if (!response.ok) throw new Error(`API вернул статус ${response.status}`);
      state.salaryStats = await response.json();
    } catch (error) { console.info("YourHR: статистика зарплат недоступна", error); state.salaryStats = null; }
    renderSalaryStats();
  }

  function renderSalaryStats() {
    const target = $("#salaryStatsPanel");
    if (!target) return;
    const stats = state.salaryStats;
    if (!stats || !stats.vacancies_with_salary) { target.innerHTML = '<p class="salary-stats-empty">Статистика зарплат пока недоступна.</p>'; return; }
    const money = value => value == null ? "—" : `${new Intl.NumberFormat("ru-RU").format(value)} ₽`;
    target.innerHTML = `
      <div class="salary-stat"><span>Вакансий с зарплатой</span><strong>${stats.vacancies_with_salary}</strong></div>
      <div class="salary-stat"><span>Средняя нижняя граница</span><strong>${money(stats.avg_from)}</strong></div>
      <div class="salary-stat"><span>Средняя верхняя граница</span><strong>${money(stats.avg_to)}</strong></div>
      <div class="salary-stat"><span>Минимальная нижняя граница</span><strong>${money(stats.min_from)}</strong></div>
      <div class="salary-stat"><span>Максимальная верхняя граница</span><strong>${money(stats.max_to)}</strong></div>`;
  }

  function updateStats() {
    const companies = new Set(state.allVacancies.map(v => v.company).filter(Boolean));
    const withSalary = state.allVacancies.filter(v => v.salaryFrom !== null || v.salaryTo !== null || (v.salaryRaw && !/зарплата не указана/i.test(v.salaryRaw))).length;
    $("#statVacancies").textContent = state.allVacancies.length.toLocaleString("ru-RU");
    $("#statCompanies").textContent = companies.size.toLocaleString("ru-RU");
    $("#statWithSalary").textContent = withSalary.toLocaleString("ru-RU");
  }

  function updateCompanyFilter() {
    const select = $("#companyFilter");
    const current = select.value;
    const companies = [...new Set(state.allVacancies.map(v => v.company).filter(Boolean))].sort((a,b) => a.localeCompare(b,"ru"));
    select.innerHTML = '<option value="">Все компании</option>' + companies.map(company => `<option value="${escapeHtml(company)}">${escapeHtml(company)}</option>`).join("");
    if (companies.includes(current)) select.value = current;
  }

  function getProfileSkills() {
    return (Array.isArray(state.profile.skills) ? state.profile.skills : []).map(normalizeText).filter(Boolean);
  }

  function getMatch(vacancy) {
    const required = (vacancy.skills || []).map(normalizeText).filter(Boolean);
    const own = getProfileSkills();
    if (!required.length || !own.length) return null;
    const matched = required.filter(skill => own.some(ownSkill => ownSkill === skill || ownSkill.includes(skill) || skill.includes(ownSkill)));
    return Math.round((matched.length / required.length) * 100);
  }

  function applyFilters() {
    const query = normalizeText($("#searchInput").value);
    const company = $("#companyFilter").value;
    const salaryMin = Number($("#salaryFilter").value) || 0;
    const sort = $("#sortSelect").value;
    let filtered = state.allVacancies.filter(vacancy => {
      const searchable = normalizeText([vacancy.title, vacancy.company, ...(vacancy.skills || [])].join(" "));
      const salaryValue = parseSalaryNumber(vacancy);
      return (!query || searchable.includes(query)) &&
        (!company || vacancy.company === company) &&
        (!salaryMin || salaryValue >= salaryMin);
    });
    if (sort === "salary-desc") filtered.sort((a,b) => parseSalaryNumber(b)-parseSalaryNumber(a));
    if (sort === "salary-asc") filtered.sort((a,b) => parseSalaryNumber(a)-parseSalaryNumber(b));
    if (sort === "title") filtered.sort((a,b) => a.title.localeCompare(b.title,"ru"));
    if (sort === "default" && getProfileSkills().length) {
      const indexed = filtered.map((vacancy, index) => ({ vacancy, index, match: getMatch(vacancy) }));
      if (indexed.some(item => item.match !== null)) {
        indexed.sort((a,b) => (b.match ?? -1) - (a.match ?? -1) || a.index - b.index);
        filtered = indexed.map(item => item.vacancy);
      }
    }
    state.visibleVacancies = filtered;
    state.shownCount = PAGE_SIZE;
    renderVacancies();
    $("#filterSummary").textContent = query || company || salaryMin
      ? `Результаты фильтрации: ${filtered.length}`
      : "Все доступные вакансии";
  }

  function renderLoading() {
    $("#vacancyGrid").innerHTML = '<div class="loading-state"><span class="spinner"></span><p>Загружаем вакансии…</p></div>';
  }

  function vacancyCard(vacancy) {
    const key = vacancyKey(vacancy);
    const saved = state.favorites.includes(key);
    const match = getMatch(vacancy);
    const skills = (vacancy.skills || []).slice(0,4);
    const external = safeExternalUrl(vacancy.link);
    const logo = (vacancy.company || "?").trim().charAt(0).toLocaleUpperCase("ru-RU") || "?";
    return `
      <article class="vacancy-card">
        <div class="vacancy-top">
          <div class="company-logo" aria-hidden="true">${escapeHtml(logo)}</div>
          <div style="flex:1;min-width:0">
            <p class="vacancy-company">${escapeHtml(vacancy.company)}</p>
            <h3 class="vacancy-title">${escapeHtml(vacancy.title)}</h3>
          </div>
          <button class="save-button ${saved ? "saved" : ""}" data-action="favorite" data-key="${escapeHtml(key)}" aria-label="${saved ? "Убрать из избранного" : "Добавить в избранное"}" title="${saved ? "Убрать из избранного" : "В избранное"}">${saved ? "♥" : "♡"}</button>
        </div>
        <div class="vacancy-salary">${escapeHtml(formatSalary(vacancy))}</div>
        <div class="vacancy-meta">
          ${vacancy.workFormat ? `<span class="meta-chip">${escapeHtml(vacancy.workFormat)}</span>` : ""}
          ${vacancy.location ? `<span class="meta-chip">${escapeHtml(vacancy.location)}</span>` : ""}
          <span class="meta-chip">HH.ru</span>
        </div>
        ${skills.length ? `<div class="vacancy-tags">${skills.map(skill => `<span class="skill-tag">${escapeHtml(skill)}</span>`).join("")}${vacancy.skills.length > skills.length ? `<span class="meta-chip">+${vacancy.skills.length-skills.length}</span>` : ""}</div>` : `<div class="vacancy-tags"><span class="meta-chip">Навыки не переданы источником</span></div>`}
        <div class="match-row"><span class="match-label">Совпадение с профилем</span>${match === null ? '<span class="match-missing">Недостаточно данных</span>' : `<span class="match-value">${match}%</span>`}</div>
        <div class="vacancy-actions"><button class="text-action" data-action="details" data-key="${escapeHtml(key)}">К вакансии →</button>${external ? `<a class="external-action" href="${escapeHtml(external)}" target="_blank" rel="noopener noreferrer">Оригинал на HH.ru ↗</a>` : '<span class="external-action">Источник не указан</span>'}</div>
      </article>`;
  }

  function renderVacancies() {
    const grid = $("#vacancyGrid");
    const list = state.visibleVacancies;
    $("#resultsCount").textContent = `${list.length} ${plural(list.length, ["вакансия", "вакансии", "вакансий"])}`;
    const current = list.slice(0, state.shownCount);
    grid.innerHTML = current.length ? current.map(vacancyCard).join("") : '<div class="empty-state"><strong>Ничего не найдено</strong><span>Измени запрос или сбрось фильтры, чтобы увидеть больше вакансий.</span></div>';
    $("#paginationRow").hidden = list.length <= state.shownCount;
  }

  function plural(number, forms) {
    const n = Math.abs(number) % 100;
    const last = n % 10;
    if (n > 10 && n < 20) return forms[2];
    if (last > 1 && last < 5) return forms[1];
    if (last === 1) return forms[0];
    return forms[2];
  }

  function renderCompanies() {
    const query = normalizeText($("#companySearch").value);
    const groups = groupByCompany(state.allVacancies).filter(group => normalizeText(group.name).includes(query));
    $("#companyResultsCount").textContent = `${groups.length} ${plural(groups.length,["компания","компании","компаний"])}`;
    $("#companyGrid").innerHTML = groups.length ? groups.map(group => `
      <article class="company-card"><div class="company-card-head"><div class="company-logo">${escapeHtml(group.name.charAt(0).toLocaleUpperCase("ru-RU"))}</div><div><h3>${escapeHtml(group.name)}</h3><p>Работодатель в подборке YourHR</p></div></div><div class="company-card-footer"><span>Вакансии</span><span class="company-vacancy-count">${group.items.length}</span></div><button class="text-action" data-action="company-filter" data-company="${escapeHtml(group.name)}">Смотреть вакансии →</button></article>
    `).join("") : '<div class="empty-state">Компании не найдены.</div>';
  }

  function groupByCompany(vacancies) {
    const map = new Map();
    vacancies.forEach(vacancy => {
      const name = vacancy.company || "Компания не указана";
      if (!map.has(name)) map.set(name, []);
      map.get(name).push(vacancy);
    });
    return [...map.entries()].map(([name,items]) => ({name,items})).sort((a,b) => b.items.length-a.items.length || a.name.localeCompare(b.name,"ru"));
  }

  function renderRanking() {
    const groups = groupByCompany(state.allVacancies);
    const max = Math.max(1,...groups.map(item => item.items.length));
    $("#rankingList").innerHTML = groups.length ? groups.map((group,index) => `
      <div class="ranking-row"><span class="rank-number">${index+1}</span><div><div class="rank-company">${escapeHtml(group.name)}</div><div class="rank-sub">По количеству вакансий в загруженной подборке</div></div><div class="rank-count">${group.items.length} ${plural(group.items.length,["вакансия","вакансии","вакансий"])}</div><div class="rank-bar"><span style="width:${Math.round(group.items.length/max*100)}%"></span></div></div>
    `).join("") : '<div class="empty-state">Пока нет данных для рейтинга.</div>';
  }

  function renderFavorites() {
    const favorites = state.allVacancies.filter(vacancy => state.favorites.includes(vacancyKey(vacancy)));
    $("#favoriteGrid").innerHTML = favorites.length ? favorites.map(vacancyCard).join("") : '<div class="empty-state"><strong>Здесь пока пусто</strong><span>Нажми на сердечко в карточке вакансии, чтобы сохранить её.</span><button class="button button-outline" data-view-link="vacancies">Перейти к вакансиям</button></div>';
  }

  function renderProfile() {
    const profile = state.profile;
    $("#profileName").value = profile.name || "";
    $("#profileEmail").value = profile.email || "";
    $("#profileRole").value = profile.role || "";
    $("#profileFormat").value = profile.format || "Не важно";
    const initials = (profile.name || "М").trim().charAt(0).toLocaleUpperCase("ru-RU") || "М";
    $("#profileAvatar").textContent = initials;
    $("#headerAvatar").textContent = initials;
    $("#headerProfileName").textContent = profile.name || "Мой профиль";
    const skills = Array.isArray(profile.skills) ? profile.skills : [];
    $("#profileSkills").innerHTML = skills.length ? skills.map((skill,index) => `<span class="profile-skill">${escapeHtml(skill)}<button class="remove-skill" data-action="remove-skill" data-index="${index}" aria-label="Удалить навык">×</button></span>`).join("") : '<span class="empty-skill-note">Пока навыки не добавлены.</span>';
  }

  function renderDetails(vacancy) {
    const match = getMatch(vacancy);
    const external = safeExternalUrl(vacancy.link);
    const saved = state.favorites.includes(vacancyKey(vacancy));
    const skillsHtml = vacancy.skills.length
      ? `<div class="vacancy-tags">${vacancy.skills.map(skill => `<span class="skill-tag">${escapeHtml(skill)}</span>`).join("")}</div>`
      : '<p>Источник данных пока не передаёт список навыков для этой вакансии. Поэтому процент совпадения с профилем не рассчитывается.</p>';
    const description = vacancy.description
      ? `<p>${escapeHtml(vacancy.description).replace(/\n/g,"<br>")}</p>`
      : '<p>Полное описание условий и обязанностей доступно в оригинальной публикации на HH.ru. Текущий API передаёт YourHR название, компанию, сведения о зарплате и ссылку на источник.</p>';
    $("#vacancyDetail").innerHTML = `
      <article class="detail-card">
        <div class="detail-head"><div class="company-logo">${escapeHtml((vacancy.company||"?").charAt(0).toLocaleUpperCase("ru-RU"))}</div><div><p class="vacancy-company">${escapeHtml(vacancy.company)}</p><h2 id="detailTitle">${escapeHtml(vacancy.title)}</h2><p>Вакансия из источника HH.ru</p></div></div>
        <div class="detail-salary">${escapeHtml(formatSalary(vacancy))}</div>
        <div class="vacancy-meta">${vacancy.location ? `<span class="meta-chip">${escapeHtml(vacancy.location)}</span>` : ""}${vacancy.workFormat ? `<span class="meta-chip">${escapeHtml(vacancy.workFormat)}</span>` : ""}${vacancy.publishedAt ? `<span class="meta-chip">Опубликовано: ${escapeHtml(vacancy.publishedAt)}</span>` : ""}</div>
        <div class="detail-section"><h3>О вакансии</h3>${description}</div>
        <div class="detail-section"><h3>Навыки и компетенции</h3>${skillsHtml}</div>
        <div class="detail-section"><h3>Совпадение с профилем</h3><p>${match === null ? "Процент совпадения пока нельзя определить: профиль или список требований вакансии не заполнен." : `Предварительное совпадение по указанным навыкам составляет ${match}%.`}</p></div>
        <div class="detail-footer"><button class="button button-outline" data-action="favorite" data-key="${escapeHtml(vacancyKey(vacancy))}">${saved ? "♥ В избранном" : "♡ В избранное"}</button>${external ? `<a class="button button-primary" href="${escapeHtml(external)}" target="_blank" rel="noopener noreferrer">Открыть на HH.ru ↗</a>` : ""}</div>
      </article>`;
  }

  function updateFavoriteCount() {
    $("#favoriteCount").textContent = state.favorites.length;
  }

  function renderAll() {
    applyFilters();
    renderCompanies();
    renderRanking();
    renderFavorites();
    renderProfile();
  }

  function switchView(view) {
    const target = document.getElementById(`view-${view}`);
    if (!target) return;
    state.currentView = view;
    $$(".view").forEach(section => section.classList.toggle("active", section.id === `view-${view}`));
    $$("[data-view-link]").forEach(button => button.classList.toggle("active", button.dataset.viewLink === view));
    $("#hero").hidden = view === "detail";
    $(".quick-stats").hidden = view === "detail";
    $("#menuToggle").setAttribute("aria-expanded", "false");
    $(".main-nav").classList.remove("open");
    if (view === "companies") renderCompanies();
    if (view === "ranking") renderRanking();
    if (view === "favorites") renderFavorites();
    if (view === "profile") renderProfile();
    window.scrollTo({top: 0, behavior: "smooth"});
  }

  async function openDetails(key) {
    const vacancy = state.allVacancies.find(item => vacancyKey(item) === String(key));
    if (!vacancy) return;
    state.selectedVacancy = vacancy;
    renderDetails(vacancy);
    switchView("detail");

    // The current API has a separate detail endpoint. Use it when an API record has an id;
    // keep the already loaded card data visible if the request fails.
    if (state.source === "api" && vacancy.id !== null && vacancy.id !== undefined) {
      try {
        const response = await fetchWithTimeout(`${API_VACANCIES_URL}/${encodeURIComponent(vacancy.id)}`, {
          headers: { Accept: "application/json" }
        }, 7000);
        if (!response.ok) return;
        const details = await response.json();
        const enriched = normalizeVacancy({ ...vacancy, ...details });
        state.selectedVacancy = enriched;
        const index = state.allVacancies.findIndex(item => vacancyKey(item) === String(key));
        if (index >= 0) state.allVacancies[index] = enriched;
        renderDetails(enriched);
      } catch (error) {
        console.info("YourHR: показываем доступные поля карточки, подробный запрос не выполнен", error);
      }
    }
  }

  function toggleFavorite(key) {
    const normalizedKey = String(key);
    if (state.favorites.includes(normalizedKey)) {
      state.favorites = state.favorites.filter(item => item !== normalizedKey);
      showToast("Вакансия удалена из избранного");
    } else {
      state.favorites.push(normalizedKey);
      showToast("Вакансия добавлена в избранное");
    }
    writeStorage(STORAGE.favorites, state.favorites);
    updateFavoriteCount();
    renderVacancies();
    renderFavorites();
    if (state.selectedVacancy) renderDetails(state.selectedVacancy);
  }

  function showToast(message) {
    const toast = $("#toast");
    toast.textContent = message;
    toast.classList.add("show");
    window.clearTimeout(showToast.timeoutId);
    showToast.timeoutId = window.setTimeout(() => toast.classList.remove("show"), 2400);
  }

  function saveProfile(event) {
    event.preventDefault();
    state.profile = {
      ...state.profile,
      name: $("#profileName").value.trim(),
      email: $("#profileEmail").value.trim(),
      role: $("#profileRole").value.trim(),
      format: $("#profileFormat").value
    };
    writeStorage(STORAGE.profile, state.profile);
    renderProfile();
    $("#profileFeedback").textContent = "Профиль сохранён в этом браузере.";
    applyFilters();
  }

  function addSkill(event) {
    event.preventDefault();
    const input = $("#skillInput");
    const value = input.value.trim();
    if (!value) return;
    if (!Array.isArray(state.profile.skills)) state.profile.skills = [];
    const exists = state.profile.skills.some(skill => normalizeText(skill) === normalizeText(value));
    if (exists) {
      showToast("Этот навык уже есть в профиле");
      return;
    }
    state.profile.skills.push(value);
    writeStorage(STORAGE.profile, state.profile);
    input.value = "";
    renderProfile();
    applyFilters();
  }

  function handleClick(event) {
    const viewLink = event.target.closest("[data-view-link]");
    if (viewLink) {
      event.preventDefault();
      switchView(viewLink.dataset.viewLink);
      return;
    }
    const action = event.target.closest("[data-action]");
    if (!action) return;
    const kind = action.dataset.action;
    if (kind === "favorite") toggleFavorite(action.dataset.key);
    if (kind === "details") openDetails(action.dataset.key);
    if (kind === "company-filter") {
      $("#companyFilter").value = action.dataset.company;
      switchView("vacancies");
      applyFilters();
    }
    if (kind === "remove-skill") {
      state.profile.skills.splice(Number(action.dataset.index), 1);
      writeStorage(STORAGE.profile, state.profile);
      renderProfile();
      applyFilters();
    }
  }

  function openAuthDialog() {
    const dialog = $("#authDialog");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else showToast("Демонстрационный профиль можно заполнить во вкладке «Мой профиль».");
  }

  function bindEvents() {
    document.addEventListener("click", handleClick);
    $("#searchInput").addEventListener("input", applyFilters);
    $("#companyFilter").addEventListener("change", applyFilters);
    $("#salaryFilter").addEventListener("input", applyFilters);
    $("#sortSelect").addEventListener("change", applyFilters);
    $("#resetFilters").addEventListener("click", () => {
      $("#searchInput").value = "";
      $("#companyFilter").value = "";
      $("#salaryFilter").value = "";
      $("#sortSelect").value = "default";
      applyFilters();
    });
    $("#refreshButton").addEventListener("click", loadVacancies);
    $("#showMoreButton").addEventListener("click", () => {
      state.shownCount += PAGE_SIZE;
      renderVacancies();
    });
    $("#companySearch").addEventListener("input", renderCompanies);
    $("#profileForm").addEventListener("submit", saveProfile);
    $("#addSkillForm").addEventListener("submit", addSkill);
    $("#backToVacancies").addEventListener("click", () => switchView("vacancies"));
    $("#menuToggle").addEventListener("click", () => {
      const open = $(".main-nav").classList.toggle("open");
      $("#menuToggle").setAttribute("aria-expanded", String(open));
    });
    $("#demoAuthForm").addEventListener("submit", event => {
      event.preventDefault();
      state.profile.name = $("#authName").value.trim();
      state.profile.email = $("#authEmail").value.trim();
      writeStorage(STORAGE.profile, state.profile);
      renderProfile();
      $("#authDialog").close();
      switchView("profile");
      showToast("Демонстрационный профиль создан");
    });
    $("#profileShortcut").addEventListener("click", () => {
      if (state.profile.name || state.profile.email) switchView("profile");
      else openAuthDialog();
    });
    document.addEventListener("keydown", event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        switchView("vacancies");
        $("#searchInput").focus();
      }
      if (event.key === "Escape" && state.currentView === "detail") switchView("vacancies");
    });
  }

  async function init() {
    bindEvents();
    renderProfile();
    updateFavoriteCount();
    await loadVacancies();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
