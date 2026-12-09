import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {SECTORS, FIELD, sectorOf, radiusFor, layout} from '../site/map.js';

const key = title => SECTORS[sectorOf(title)].key;

test('titles land in the wedge of their named specialism',()=>{
  assert.equal(key('Performance Marketing Manager'),'performance');
  assert.equal(key('Senior PPC Manager'),'performance');
  assert.equal(key('Director, Demand Generation'),'demand');
  assert.equal(key('Organic Growth Manager'),'organic');
  assert.equal(key('Product Marketing Manager - India'),'product');
  assert.equal(key('Growth Marketing Manager'),'growth');
  assert.equal(key('Head of Marketing - India'),'general');
});

test('stronger matches sit closer to the centre',()=>{
  assert.ok(radiusFor(90) < radiusFor(60));
  assert.equal(radiusFor(100),FIELD.inner);
  assert.equal(radiusFor(10),FIELD.outer);
});

test('published roles are placed inside the field without piling up, deterministically',()=>{
  const jobs=JSON.parse(readFileSync(new URL('../site/data/jobs.json',import.meta.url))).jobs.map(job=>({id:job.id,title:job.title,fit:job.fit.total}));
  const placed=layout(jobs);
  assert.equal(placed.length,jobs.length);
  assert.deepEqual(layout(jobs),placed);
  for (const node of placed) {
    const radius=Math.hypot(node.x-300,node.y-300);
    assert.ok(radius>=FIELD.inner-1 && radius<=FIELD.outer+1);
  }
  let closest=Infinity;
  for (let i=0;i<placed.length;i++) for (let j=i+1;j<placed.length;j++) closest=Math.min(closest,Math.hypot(placed[i].x-placed[j].x,placed[i].y-placed[j].y));
  assert.ok(closest>=FIELD.node*1.5,`closest pair ${closest}`);
});
