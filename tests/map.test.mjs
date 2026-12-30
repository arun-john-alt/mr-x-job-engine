import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {SECTORS, FIELD, sectorOf, radiusFor, layout, arrange, closestPair} from '../site/map.js';

const key = title => SECTORS[sectorOf(title)].key;

test('titles land in the wedge of their named specialism',()=>{
  assert.equal(key('Performance Marketing Manager'),'performance');
  assert.equal(key('Senior PPC Manager'),'performance');
  assert.equal(key('Director, Demand Generation'),'demand');
  assert.equal(key('Organic Growth Manager'),'organic');
  assert.equal(key('Product Marketing Manager - India'),'product');
  assert.equal(key('Growth Marketing Manager'),'growth');
  assert.equal(key('Head of Marketing - India'),'general');
  assert.equal(key(''),'general');
});

test('stronger matches sit closer to the centre',()=>{
  assert.ok(radiusFor(90) < radiusFor(60));
  assert.equal(radiusFor(100),FIELD.inner);
  assert.equal(radiusFor(10),FIELD.outer);
});

// Frozen from the listing of 30 December 2026. The scan runs only after these tests pass, so they must never read what a
// scan writes: a busier listing would fail them and stop every later scan.
const listed=JSON.parse(readFileSync(new URL('./fixtures/field-roles.json',import.meta.url)));
const seeded=seed=>()=>(seed=(seed*1103515245+12345)%2147483648)/2147483648;
// Real titles with real scores, drawn at random: how a longer listing would most likely look.
const drawn=size=>{const random=seeded(size),pick=()=>listed[Math.floor(random()*listed.length)];return Array.from({length:size},(_,index)=>({id:`role-${index}`,title:pick().title,fit:pick().fit}));};
// The two hardest shapes: one specialism holding every role, with evenly spread scores and with one score.
const even=size=>Array.from({length:size},(_,index)=>({id:`role-${index}`,title:`Marketing Manager ${index}`,fit:40+(index*7)%55}));
const equal=size=>even(size).map(job=>({...job,fit:62}));

function inside(jobs,nodes) {
  assert.equal(nodes.length,jobs.length);
  const fits=new Map(jobs.map(job=>[job.id,job.fit]));
  for (const node of nodes) {
    const radius=Math.hypot(node.x-300,node.y-300);
    assert.ok(radius>=FIELD.inner-1 && radius<=FIELD.outer+1);
    assert.ok(Math.abs(radius-radiusFor(fits.get(node.id)))<=35,'a mark stays near the distance its match earns');
  }
}

test('listed roles are placed inside the field without piling up, deterministically',()=>{
  const placed=layout(listed);
  inside(listed,placed);
  assert.deepEqual(layout(listed),placed);
  assert.ok(closestPair(placed)>=FIELD.node*1.5,`closest pair ${closestPair(placed)}`);
});

test('no two marks touch at 100, 150 or 250 roles, whatever the mix of titles and scores',()=>{
  for (const size of [100,150,250]) for (const [shape,make] of Object.entries({drawn,even,equal})) {
    const jobs=make(size),{node,nodes}=arrange(jobs);
    inside(jobs,nodes);
    assert.ok(closestPair(nodes)>=node*2,`${size} ${shape}: closest pair ${closestPair(nodes)} for marks of radius ${node}`);
    assert.ok(node>=8,`${size} ${shape}: marks of radius ${node} are too small to read`);
    assert.deepEqual(arrange(jobs),{node,nodes});
  }
});

test('a short list keeps full-size marks, and an empty one draws nothing',()=>{
  assert.equal(arrange(listed.slice(0,20)).node,FIELD.node);
  assert.equal(arrange(listed.slice(0,62)).node,12);
  assert.deepEqual(arrange([]).nodes,[]);
});
