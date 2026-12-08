import test from 'node:test';
import assert from 'node:assert/strict';
import {isFresh,visibleJobs,loadSaved,reliability,groupJobs,availabilityNotice} from '../site/model.js';
const now = new Date('2026-12-07T10:00:00Z');
const role = {id:'a',company:'Employer',title:'Growth Marketing Manager',location:'Bangalore, India',lastConfirmedOpenAt:'2026-12-07T09:00:00Z',fit:{total:75,supported:['Paid acquisition']}};
const filters = {query:'',location:'all',minimum:0,savedOnly:false};

test('48-hour boundary hides stale and future confirmations',()=>{
  assert.equal(isFresh({...role,lastConfirmedOpenAt:'2026-12-05T10:00:00Z'},now),false);
  assert.equal(isFresh({...role,lastConfirmedOpenAt:'2026-12-05T10:00:01Z'},now),true);
  assert.equal(isFresh({...role,lastConfirmedOpenAt:'2026-12-07T10:00:01Z'},now),false);
});
test('Bengaluru includes Bangalore without widening to other cities',()=>{
  assert.equal(visibleJobs([role],{...filters,location:'bengaluru'},{},now).length,1);
  assert.equal(visibleJobs([{...role,location:'Mumbai'}],{...filters,location:'bengaluru'},{},now).length,0);
});
test('saved filter and search combine without surfacing expired roles',()=>{
  assert.equal(visibleJobs([role],{...filters,savedOnly:true,query:'  PAID  '},{a:true},now).length,1);
  assert.equal(visibleJobs([role],{...filters,savedOnly:true},{},now).length,0);
  assert.equal(visibleJobs([role],{...filters,minimum:80},{},now).length,0);
});
test('malformed and disabled storage do not prevent browsing',()=>{
  assert.deepEqual(loadSaved({getItem(){return '{broken';}}),{});
  assert.deepEqual(loadSaved({getItem(){throw new Error('blocked');}}),{});
  assert.deepEqual(loadSaved({getItem(){return '[]';}}),{});
});
test('multiple observations in one IST day cannot fake seven-day reliability',()=>{
  const observations=Array.from({length:10},()=>({checkedAt:now.toISOString()}));
  assert.deepEqual(reliability(observations,now),{days:1,required:7});
});


test('primary and international results stay separate, including saved roles',()=>{
  const foreign={...role,id:'b',lane:'international',location:'Global (remote)'};
  assert.deepEqual(visibleJobs([role,foreign],{...filters,lane:'primary'},{},now).map(job=>job.id),['a']);
  assert.deepEqual(visibleJobs([role,foreign],{...filters,lane:'international'},{},now).map(job=>job.id),['b']);
  assert.equal(visibleJobs([role,foreign],{...filters,savedOnly:true},{a:true,b:true},now).length,2);
});

test('company groups preserve every filtered role and rank by the best match',()=>{
  const jobs=[{...role,id:'b',company:'Sarvam',fit:{...role.fit,total:52}},{...role,id:'c',company:'Sarvam',fit:{...role.fit,total:82}},role];
  const groups=groupJobs(jobs);
  assert.deepEqual(groups.map(group=>group.company),['Sarvam','Employer']);
  assert.deepEqual(groups[0].jobs.map(job=>job.id),['c','b']);
  assert.equal(new Set(groups.flatMap(group=>group.jobs.map(job=>job.id))).size,3);
  assert.equal(jobs[0].id,'b');
  const filtered=visibleJobs(jobs,{...filters,minimum:80},{},now);
  assert.deepEqual(groupJobs(filtered).map(group=>group.jobs.length),[1]);
});

test('retained and currently missing evidence stays visibly uncertain without declaring closure',()=>{
  assert.equal(availabilityNotice({...role,refreshState:'Exact employer application evidence checked'}),'');
  assert.match(availabilityNotice({...role,refreshState:'Not returned in this scan; closure unconfirmed'}),/Availability needs confirmation/);
  assert.match(availabilityNotice(role,true),/Missing from the current employer feed/);
});
