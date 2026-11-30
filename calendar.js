/* Public-post calendar. UTC arithmetic keeps date-only records stable in every timezone. */
(function (global) {
  const DAY = 86400000;
  const escape = (v = '') => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const key = date => date.toISOString().slice(0, 10);
  const parse = value => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '')) return null;
    const date = new Date(value + 'T00:00:00Z');
    return Number.isFinite(+date) && key(date) === value ? date : null;
  };
  const today = () => new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Seoul'}).format(new Date());
  const href = post => '/post/' + post.route.split('/').map(encodeURIComponent).join('/') + '/';
  function isoWeek(date) {
    const thursday = new Date(+date);
    thursday.setUTCDate(thursday.getUTCDate() + 3 - (thursday.getUTCDay() + 6) % 7);
    const year = thursday.getUTCFullYear();
    const number = Math.ceil(((+thursday - Date.UTC(year, 0, 1)) / DAY + 1) / 7);
    return {year, number};
  }
  function monthRows(year, month) {
    const first = new Date(Date.UTC(year, month, 1));
    const start = +first - first.getUTCDay() * DAY;
    const count = Math.ceil((first.getUTCDay() + new Date(Date.UTC(year, month + 1, 0)).getUTCDate()) / 7);
    return Array.from({length:count}, (_, w) => Array.from({length:7}, (_, d) => new Date(start + (w * 7 + d) * DAY)));
  }
  function groupPosts(posts) {
    const groups = new Map();
    for (const post of posts) {
      if (post.section === 'weekly' || post.kind === 'plan' || post.kind === 'project') continue;
      const value = post.activity_date || post.date;
      if (!parse(value)) continue;
      if (!groups.has(value)) groups.set(value, []);
      groups.get(value).push(post);
    }
    return groups;
  }
  function groupWeeks(posts) {
    const groups = new Map();
    for (const post of posts.filter(p => p.section === 'weekly')) {
      const date = parse(post.date);
      const fallback = date ? isoWeek(date) : null;
      const weeks = post.weeks?.length ? post.weeks : fallback ? [`${fallback.year}-W${String(fallback.number).padStart(2,'0')}`] : [];
      for (const week of new Set(weeks)) {
        if (!groups.has(week)) groups.set(week, []);
        groups.get(week).push(post);
      }
    }
    return groups;
  }
  function studyStats(posts) {
    const questions = new Set(), topics = new Map(), retries = new Set();
    for (const post of posts.filter(p => p.kind === 'solution')) {
      const question = post.question_id || post.route;
      questions.add(question);
      if (post.attempt > 1) retries.add(question + ':' + post.attempt);
      for (const topic of new Set(post.topics || [])) {
        if (!topics.has(topic)) topics.set(topic, new Set());
        topics.get(topic).add(question);
      }
    }
    return {questions:questions.size, retries:retries.size, topics:[...topics].map(([topic, ids]) => [topic, ids.size]).sort((a,b) => b[1]-a[1])};
  }
  let serial = 0;
  function mount(container, posts, title = '공개 글 달력', options = {}) {
    const id = 'calendar-popup-' + (++serial), groups = groupPosts(posts), weekly = groupWeeks(posts);
    let current = parse(today()), timer, active = null, pinned = false, restoringFocus = false;
    current.setUTCDate(1);
    container.classList.add('activity-calendar');
    container.innerHTML = `<div class="calendar-heading"><div><p class="eyebrow">PUBLIC ARCHIVE</p><h2 class="calendar-period-title">${escape(title)}</h2></div><div class="calendar-nav"><button type="button" data-move="-1" aria-label="이전 달">←</button><button type="button" class="calendar-month" aria-label="연도와 월 선택" aria-haspopup="dialog" aria-expanded="false" aria-controls="${id}-picker"></button><button type="button" data-move="1" aria-label="다음 달">→</button></div></div><div id="${id}-picker" class="calendar-picker" role="dialog" aria-label="연도와 월 선택" hidden></div><div class="calendar-body"></div><div id="${id}" class="calendar-popup" role="region" aria-label="선택 날짜의 공개 글" hidden></div>`;
    const popup = container.querySelector('.calendar-popup');
    const picker = container.querySelector('.calendar-picker');
    const monthButton = container.querySelector('.calendar-month');
    let pickerYear = current.getUTCFullYear(), pickerMode = 'months';
    function closePicker(restore = false) {
      picker.hidden = true;
      monthButton.setAttribute('aria-expanded', 'false');
      if (restore) monthButton.focus();
    }
    function positionPicker() {
      if (picker.hidden) return;
      const rect = monthButton.getBoundingClientRect();
      picker.style.left = Math.max(12, Math.min(rect.left, innerWidth - picker.offsetWidth - 12)) + 'px';
      picker.style.top = Math.max(12, rect.bottom + picker.offsetHeight + 12 > innerHeight ? rect.top - picker.offsetHeight - 8 : rect.bottom + 8) + 'px';
    }
    function drawPicker(focusSelector) {
      const months = pickerMode === 'months';
      const decade = Math.floor(pickerYear / 10) * 10;
      const label = months ? `${pickerYear}년` : `${decade}–${decade + 9}`;
      picker.setAttribute('aria-label', months ? `${pickerYear}년 월 선택` : '연도 선택');
      picker.innerHTML = `<div class="picker-heading"><button type="button" data-picker-step="-1" aria-label="${months ? '이전 연도' : '이전 10년'}">←</button>${months ? `<button type="button" class="picker-title" aria-label="연도 선택">${label}</button>` : `<strong>${label}</strong>`}<button type="button" data-picker-step="1" aria-label="${months ? '다음 연도' : '다음 10년'}">→</button></div><div class="picker-grid">${Array.from({length:12}, (_, i) => {
        const value = months ? i : decade - 1 + i;
        const selected = months ? pickerYear === current.getUTCFullYear() && i === current.getUTCMonth() : value === current.getUTCFullYear();
        return `<button type="button" data-picker-value="${value}" aria-pressed="${selected}"${!months && (i === 0 || i === 11) ? ' class="outside"' : ''}>${months ? `${i + 1}월` : value}</button>`;
      }).join('')}</div><div class="picker-footer"><button type="button" data-today>현재로 돌아가기</button></div>`;
      picker.querySelector('[data-today]').onclick = () => { current = parse(today()); current.setUTCDate(1); render(); monthButton.focus(); };
      picker.querySelector('.picker-title')?.addEventListener('click', () => { pickerMode = 'years'; drawPicker('[aria-pressed="true"]'); });
      picker.querySelectorAll('[data-picker-step]').forEach(button => button.onclick = () => {
        const step = Number(button.dataset.pickerStep);
        pickerYear = Math.max(100, Math.min(9900, pickerYear + step * (months ? 1 : 10)));
        drawPicker(`[data-picker-step="${step}"]`);
      });
      picker.querySelectorAll('[data-picker-value]').forEach(button => button.onclick = () => {
        const value = Number(button.dataset.pickerValue);
        if (months) {
          current = new Date(Date.UTC(pickerYear, value, 1));
          render();
          monthButton.focus();
        } else {
          pickerYear = value;
          pickerMode = 'months';
          drawPicker('.picker-title');
        }
      });
      positionPicker();
      if (focusSelector) (picker.querySelector(focusSelector) || picker.querySelector('[data-picker-value]')).focus();
    }
    function openPicker() {
      close();
      pickerYear = current.getUTCFullYear();
      pickerMode = 'months';
      picker.hidden = false;
      monthButton.setAttribute('aria-expanded', 'true');
      drawPicker('[aria-pressed="true"]');
    }
    monthButton.onclick = () => picker.hidden ? openPicker() : closePicker();
    monthButton.addEventListener('keydown', event => { if (event.key === 'ArrowDown') { event.preventDefault(); openPicker(); } });
    picker.addEventListener('keydown', event => {
      if (event.key === 'Escape') { event.preventDefault(); closePicker(true); return; }
      const buttons = [...picker.querySelectorAll('[data-picker-value]')];
      const index = buttons.indexOf(document.activeElement);
      const offset = {ArrowLeft:-1, ArrowRight:1, ArrowUp:-3, ArrowDown:3}[event.key];
      if (index >= 0 && offset) {
        event.preventDefault();
        buttons[(index + offset + buttons.length) % buttons.length].focus();
      }
    });

    function close() {
      clearTimeout(timer);
      popup.hidden = true;
      if (active) active.setAttribute('aria-expanded', 'false');
      active = null;
      pinned = false;
    }
    function later() { if (!pinned) timer = setTimeout(close, 180); }
    function open(button) {
      closePicker();
      clearTimeout(timer);
      if (active) active.setAttribute('aria-expanded', 'false');
      active = button;
      active.setAttribute('aria-expanded', 'true');
      const week = button.dataset.week;
      const date = week ? week.replace('-W', '년 ') + '주차 · ' + button.dataset.range : button.dataset.date;
      const entries = (week ? weekly.get(week) : groups.get(date)) || [];
      if (!entries.length) { close(); return; }
      popup.innerHTML = `<div class="calendar-popup-heading"><strong>${escape(date)}</strong><button type="button" aria-label="날짜 목록 닫기">×</button></div>` + (entries.length ? `<ul>${entries.map(post => `<li><a href="${href(post)}">${escape(post.title)}</a><small>${post.kind === 'solution' ? (post.attempt > 1 ? '재풀이' : '문제 풀이') : post.kind === 'project' ? '프로젝트' : post.section === 'weekly' ? '주간회고' : '글'}</small></li>`).join('')}</ul>` : '<p>이 날짜에 공개된 글이 없습니다.</p>');
      popup.querySelector('button').onclick = () => { const previous = active; close(); restoringFocus = true; previous?.focus(); restoringFocus = false; };
      popup.hidden = false;
      position();
    }
    function position() {
      if (!active || popup.hidden) return;
      const rect = active.getBoundingClientRect();
      const width = popup.offsetWidth, height = popup.offsetHeight;
      popup.style.left = Math.max(12, Math.min(rect.left, innerWidth - width - 12)) + 'px';
      popup.style.top = Math.max(12, rect.bottom + height + 12 > innerHeight ? rect.top - height - 8 : rect.bottom + 8) + 'px';
    }
    function render() {
      close();
      closePicker();
      const year = current.getUTCFullYear(), month = current.getUTCMonth();
      const monthKey = `${year}-${String(month + 1).padStart(2,'0')}`;
      if (options.monthlyPlans) {
        const label = `${year}년 ${month + 1}월`;
        const plan = posts.find(post => post.kind === 'plan' && post.month === monthKey && post.has_plan);
        container.querySelector('.calendar-period-title').innerHTML = plan
          ? `<a href="${href(plan)}" aria-label="${escape(plan.title)} 읽기">${escape(label)}</a>` : escape(label);
        container.querySelector('.calendar-period-title').classList.add('month-plan-title');
      }
      monthButton.textContent = `${year}.${String(month + 1).padStart(2,'0')}`;
      monthButton.setAttribute('aria-label', `${year}년 ${month + 1}월, 연도와 월 선택`);
      container.querySelector('.calendar-body').innerHTML = `<table class="calendar-table"><thead><tr>${['일','월','화','수','목','금','토'].map(day => `<th scope="col">${day}</th>`).join('')}<th scope="col">회고</th></tr></thead><tbody>${monthRows(year,month).map(row => {
        const week = isoWeek(row[1]);
        const weekKey = `${week.year}-W${String(week.number).padStart(2,'0')}`;
        const reviews = weekly.get(weekKey) || [];
        const label = `W${String(week.number).padStart(2,'0')}`;
        const heading = reviews.length ? `<button type="button" class="calendar-week-button" data-week="${weekKey}" data-range="${key(row[1])} ~ ${key(new Date(+row[1] + 6 * DAY))}" aria-label="${week.year}년 ${week.number}주차, 주간회고 ${reviews.length}개" aria-controls="${id}" aria-expanded="false">${label}</button>` : label;
        return `<tr class="${reviews.length ? 'has-weekly' : ''}">${row.map(date => {
          const dateKey = key(date), entries = groups.get(dateKey) || [], outside = date.getUTCMonth() !== month;
          const classes = `calendar-day${outside ? ' outside' : ''}${entries.length ? ' has-posts' : ''}`;
          const content = `<span>${date.getUTCDate()}</span>${entries.length ? `<small>${entries.length}<span class="sr-only">개 글</span></small>` : ''}`;
          const current = dateKey === today() ? 'aria-current="date"' : '';
          return `<td>${entries.length ? `<button type="button" class="${classes}" data-date="${dateKey}" aria-label="${dateKey}, 공개 글 ${entries.length}개" aria-controls="${id}" aria-expanded="false" ${current}>${content}</button>` : `<span class="${classes} empty-day" ${current}>${content}</span>`}</td>`;
        }).join('')}<th scope="row" class="calendar-week" title="${week.year}년 ${week.number}주차">${heading}</th></tr>`;
      }).join('')}</tbody></table>`;
      container.querySelectorAll('button[data-date], button[data-week]').forEach(button => {
        button.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') { pinned = false; open(button); } });
        button.addEventListener('pointerleave', later);
        button.addEventListener('focus', () => { if (!restoringFocus) open(button); });
        button.addEventListener('click', () => { pinned = true; open(button); });
        button.addEventListener('keydown', e => { if (e.key === 'ArrowDown' && !popup.hidden) { e.preventDefault(); popup.querySelector('a, button')?.focus(); } });
      });
    }
    container.querySelectorAll('[data-move]').forEach(button => button.onclick = () => { current.setUTCMonth(current.getUTCMonth() + Number(button.dataset.move)); render(); });
    popup.addEventListener('pointerenter', () => clearTimeout(timer));
    popup.addEventListener('pointerleave', later);
    container.addEventListener('focusout', e => { if (e.relatedTarget && !container.contains(e.relatedTarget)) { close(); closePicker(); } });
    document.addEventListener('pointerdown', e => { if (!container.contains(e.target)) { close(); closePicker(); } else if (!picker.contains(e.target) && e.target !== monthButton) closePicker(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') { close(); closePicker(); } });
    window.addEventListener('scroll', () => { position(); positionPicker(); }, {passive:true});
    window.addEventListener('resize', () => { close(); closePicker(); });
    render();
  }
  function mountProject(container, allPosts) {
    const route = container.dataset.projectArchive;
    const records = allPosts.filter(p => p.project === route && p.route !== route);
    const stats = studyStats(records);
    container.innerHTML = `<div class="study-stats"><div><strong>${stats.questions}</strong><span>공개 풀이 문제</span></div><div><strong>${stats.retries}</strong><span>공개 재풀이</span></div><div><strong>${stats.topics.length}</strong><span>다룬 주제</span></div></div><p class="calendar-caption">공개된 풀이 기록 기준입니다.</p><div class="project-calendar"></div><h3>주제별 풀이 현황</h3>${stats.topics.length ? `<ul>${stats.topics.map(([topic,count]) => `<li>${escape(topic)} <strong>${count}문제</strong></li>`).join('')}</ul>` : '<p class="archive-empty">아직 공개된 풀이 기록이 없습니다.</p>'}<h3>최근 풀이 기록</h3>${records.length ? `<ul>${[...records].sort((a,b) => (b.activity_date || b.date).localeCompare(a.activity_date || a.date)).slice(0,10).map(post => `<li><a href="${href(post)}">${escape(post.title)}</a> <small>${escape(post.activity_date || post.date)}</small></li>`).join('')}</ul>` : '<p class="archive-empty">아직 공개된 풀이 기록이 없습니다.</p>'}`;
    mount(container.querySelector('.project-calendar'), records, '학습 기록 달력');
  }
  const api = {parse, key, isoWeek, monthRows, groupPosts, groupWeeks, studyStats, mount, mountProject};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else global.BlogCalendar = api;
})(globalThis);
