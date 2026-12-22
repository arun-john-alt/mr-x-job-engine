import test from 'node:test';
import assert from 'node:assert/strict';
import {mergeMarks} from '../site/field3d.js';

const node = (id, company, fit, extra = {}) => ({id, company, fit, x:fit, z:-fit, angle:fit / 100, height:fit / 2, logo:`${id}.svg`, monogram:company.slice(0, 2), saved:false, passed:false, isNew:false, ...extra});

test('roles at one employer become one mark at its best match', () => {
  const marks = mergeMarks([node('a', 'Acme', 60), node('b', 'Bolt', 80), node('c', 'Acme', 90), node('d', 'Acme', 70)]);
  assert.equal(marks.length, 2);
  const acme = marks.find(mark => mark.company === 'Acme');
  assert.equal(acme.count, 3);
  assert.deepEqual([...acme.ids].sort(), ['a', 'c', 'd']);
  assert.deepEqual([acme.id, acme.x, acme.z, acme.angle, acme.height, acme.logo], ['c', 90, -90, 0.9, 45, 'c.svg']);
  assert.equal(marks.find(mark => mark.company === 'Bolt').count, 1);
});

test('a mark keeps the order of its first role and ties go to the first role', () => {
  const marks = mergeMarks([node('a', 'Acme', 70), node('b', 'Bolt', 80), node('c', 'Acme', 70)]);
  assert.deepEqual(marks.map(mark => mark.company), ['Acme', 'Bolt']);
  assert.equal(marks[0].id, 'a');
});

test('saved if any, passed only if all, new if any', () => {
  const [mixed] = mergeMarks([node('a', 'Acme', 90, {passed:true}), node('b', 'Acme', 60, {saved:true}), node('c', 'Acme', 50, {isNew:true})]);
  assert.deepEqual([mixed.saved, mixed.passed, mixed.isNew], [true, false, true]);
  const [gone] = mergeMarks([node('a', 'Acme', 90, {passed:true}), node('b', 'Acme', 60, {passed:true})]);
  assert.deepEqual([gone.saved, gone.passed, gone.isNew], [false, true, false]);
});

test('opening goes to the best role that is not passed, else the best', () => {
  const [mark] = mergeMarks([node('a', 'Acme', 90, {passed:true}), node('b', 'Acme', 60), node('c', 'Acme', 75)]);
  assert.equal(mark.id, 'c');
  assert.equal(mark.x, 90, 'the mark still stands at the best match');
  const [gone] = mergeMarks([node('a', 'Acme', 60, {passed:true}), node('b', 'Acme', 90, {passed:true})]);
  assert.equal(gone.id, 'b');
});

test('roles without an employer keep a mark each, and bad input never throws', () => {
  assert.equal(mergeMarks([node('a', '', 50), node('b', '', 60)]).length, 2);
  assert.deepEqual(mergeMarks(undefined), []);
  assert.deepEqual(mergeMarks([null, {}]), []);
  const [odd] = mergeMarks([{id:'a', company:'Acme', fit:'x', height:-5}]);
  assert.deepEqual([odd.fit, odd.x, odd.z, odd.height, odd.monogram, odd.logo], [0, 0, 0, 0, '', null]);
});
