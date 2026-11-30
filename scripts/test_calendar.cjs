const assert = require('node:assert/strict');
const calendar = require('../calendar.js');
assert.deepEqual(calendar.isoWeek(calendar.parse('2021-01-01')), {year:2020, number:53});
assert.deepEqual(calendar.isoWeek(calendar.parse('2026-12-31')), {year:2026, number:53});
assert.deepEqual(calendar.isoWeek(calendar.parse('2027-01-04')), {year:2027, number:1});
assert.equal(calendar.parse('2026-02-30'), null);
const rows = calendar.monthRows(2026, 10);
assert.equal(calendar.key(rows[0][0]), '2026-11-01');
assert.equal(calendar.key(rows.at(-1).at(-1)), '2026-12-05');
assert.equal(rows[0][0].getUTCDay(), 0);
const records = [
 {route:'project/pe-study/q1',kind:'solution',question_id:'q1',attempt:1,topics:['DB','DB'],date:'2026-11-02',activity_date:'2026-11-01'},
 {route:'project/pe-study/q1-retry',kind:'solution',question_id:'q1',attempt:2,topics:['DB','Security'],date:'2026-11-03'},
 {route:'project/pe-study/q2',kind:'solution',question_id:'q2',attempt:1,topics:['Security'],date:'2026-11-03'},
 {route:'project/pe-study',kind:'project',date:'2026-11-01'}
];
assert.equal(calendar.groupPosts(records).get('2026-11-01').length, 1);
assert.deepEqual(calendar.studyStats(records), {questions:2,retries:1,topics:[['Security',2],['DB',1]]});
console.log('ISO weeks, month boundaries, activity dates and unique question/retry/topic counts passed');
const weekly = [{route:'periodic/weekly/review',section:'weekly',date:'2026-10-31',weeks:['2026-W38','2026-W39']}];
assert.equal(calendar.groupPosts(weekly).size, 0);
assert.equal(calendar.groupWeeks(weekly).get('2026-W38').length, 1);
assert.equal(calendar.groupWeeks(weekly).get('2026-W39').length, 1);
assert.equal(calendar.groupWeeks(weekly).has('2026-W44'), false);
console.log('Weekly reviews map to explicit week rows, never publication-day cells');

assert.equal(calendar.groupPosts([{kind:'plan',date:'2026-11-01',month:'2026-11'}]).size, 0);

assert.equal(calendar.groupPosts([{kind:'project',date:'2026-11-01',project_period:'2026.06 ~ 진행 중'}]).size,0);
