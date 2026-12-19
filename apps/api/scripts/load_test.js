// Merenje brzine (docs/design/brzina-v1.md). Radi sa k6 2.4.0:
//   k6 run -e API=http://127.0.0.1:8099 -e WEB=http://127.0.0.1:3055 apps/api/scripts/load_test.js
// Za API mora da bude podignuto API_RATE_LIMIT_PER_MINUTE, jer svi zahtevi stizu sa jedne adrese.
//   VUS=1,16     broj istovremenih korisnika, bez pauze izmedju zahteva
//   SECONDS=10   trajanje svake stavke
//   HEAVY=16     uz sve stavke toliko korisnika bez prestanka trazi ponude bez mesta
//   ONLY=a,b     samo te stavke; spore se pustaju jedna po jedna, da ne udju jedna drugoj u vreme
import http from 'k6/http';
import { check } from 'k6';

const API = __ENV.API || 'http://127.0.0.1:8099';
const WEB = __ENV.WEB;
const SECONDS = Number(__ENV.SECONDS || 10);
const VUS = (__ENV.VUS || '1,16').split(',').map(Number);

const PLACES = ['hanioti', 'pefkohori', 'polihrono', 'krf', 'tasos', 'solun', 'lefkada', 'budva', 'sarti', 'krit'];
const QUERIES = ['ha', 'grcka', 'krf', 'neos mar', 'budv', 'hanoti', 'a', 'pefko', 'solun', 'zakin'];
const pick = (list) => list[Math.floor(Math.random() * list.length)];
const day = (offset) => new Date(Date.now() + offset * 86400000).toISOString().slice(0, 10);
const adults = () => 1 + Math.floor(Math.random() * 4);

/** Mesto i mesec dana: ono sto posetilac najcesce trazi. */
const typical = () => {
  const from = Math.floor(Math.random() * 100);
  return `destinationSlug=${pick(PLACES)}&adults=${adults()}&dateFrom=${day(from)}&dateTo=${day(from + 30)}`;
};

const TARGETS = {
  search_typical: () => `${API}/api/search?${typical()}`,
  search_country: () => `${API}/api/search?destinationSlug=grcka&adults=${adults()}`,
  search_filters: () =>
    `${API}/api/search?destinationSlug=grcka&adults=2&priceMin=500&priceMax=1200&nightsMin=7&nightsMax=10&boardType=HB&sortBy=DATE`,
  search_all: () => `${API}/api/search?adults=${adults()}`,
  search_worst: () => `${API}/api/search?adults=2&sortBy=UPDATED&sortDir=DESC&page=20&pageSize=100`,
  offer: ({ ids }) => `${API}/api/offers/${pick(ids)}?adults=2`,
  destinations: () => `${API}/api/destinations?q=${encodeURIComponent(pick(QUERIES))}`,
  ...(WEB && {
    page_search: () => `${WEB}/pretraga?${typical()}`,
    page_offer: ({ ids }) => `${WEB}/ponuda/${pick(ids)}?adults=2`,
  }),
};

const only = __ENV.ONLY && __ENV.ONLY.split(',');
const scenarios = {};
const thresholds = {};
const HEAVY = Number(__ENV.HEAVY || 0);
let start = HEAVY ? 5 : 0;
for (const name of Object.keys(TARGETS).filter((n) => !only || only.includes(n))) {
  for (const vus of VUS) {
    const id = `${name}_${vus}`;
    scenarios[id] = {
      executor: 'constant-vus', vus, duration: `${SECONDS}s`, startTime: `${start}s`,
      gracefulStop: '60s', env: { TARGET: name },
    };
    // Prag koji uvek prolazi: k6 samo za stavke sa pragom daje posebne brojeve.
    for (const metric of ['http_req_duration', 'http_req_failed', 'http_reqs']) {
      thresholds[`${metric}{scenario:${id}}`] = [metric === 'http_req_duration' ? 'p(95)>=0' : metric === 'http_reqs' ? 'count>=0' : 'rate>=0'];
    }
    start += SECONDS + 3;
  }
}
if (HEAVY) {
  scenarios.heavy = {
    executor: 'constant-vus', vus: HEAVY, duration: `${start}s`, gracefulStop: '0s', env: { TARGET: 'search_all' },
  };
  for (const metric of ['http_req_duration', 'http_req_failed', 'http_reqs']) thresholds[`${metric}{scenario:heavy}`] = thresholds[`${metric}{scenario:${Object.keys(scenarios)[0]}}`];
}
export const options = { scenarios, thresholds, summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'] };

export function setup() {
  const ids = new Set();
  for (const place of PLACES) {
    for (const offer of http.get(`${API}/api/search?destinationSlug=${place}&pageSize=100`).json('data')) ids.add(offer.offerId);
  }
  return { ids: [...ids] };
}

export default function (data) {
  const res = http.get(TARGETS[__ENV.TARGET](data), { timeout: '60s', tags: { name: __ENV.TARGET } });
  check(res, { 'odgovor 200': (r) => r.status === 200 });
}

export function handleSummary({ metrics }) {
  const of = (metric, id) => metrics[`${metric}{scenario:${id}}`].values;
  const ms = (value) => (value === undefined ? '-' : value.toFixed(0));
  const rows = Object.keys(scenarios).map((id) => {
    const time = of('http_req_duration', id);
    const { count } = of('http_reqs', id);
    return [id, count, (count / (id === 'heavy' ? start : SECONDS)).toFixed(1), ms(time.med), ms(time['p(95)']), ms(time['p(99)']), ms(time.max),
      (100 * of('http_req_failed', id).rate).toFixed(1)];
  });
  const table = [['stavka_korisnika', 'zahteva', 'u_sekundi', 'p50_ms', 'p95_ms', 'p99_ms', 'max_ms', 'greske_%'], ...rows];
  return { stdout: `${table.map((row) => row.map((v, i) => String(v)[i ? 'padStart' : 'padEnd'](i ? 11 : 22)).join('')).join('\n')}\n` };
}
