import test from 'node:test';
import assert from 'node:assert/strict';
import {isFresh,visibleJobs,loadSaved,reliability,groupJobs,availabilityNotice,postedLabel,newSinceLastVisit,loadPassed,triageProgress,decide} from '../site/model.js';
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

test('newest sort orders by posting date, keeps undated roles last and groups follow it',()=>{
  const jobs=[{...role,id:'old',company:'A',publishedAt:'2026-10-01',fit:{...role.fit,total:90}},{...role,id:'new',company:'B',publishedAt:'2026-12-06',fit:{...role.fit,total:40}},{...role,id:'undated',company:'C',publishedAt:'',fit:{...role.fit,total:99}}];
  assert.deepEqual(visibleJobs(jobs,{...filters,sort:'newest'},{},now).map(job=>job.id),['new','old','undated']);
  assert.deepEqual(visibleJobs(jobs,{...filters,sort:'match'},{},now).map(job=>job.id),['undated','old','new']);
  assert.deepEqual(groupJobs(jobs,'newest').map(group=>group.company),['B','A','C']);
});

test('posting age is stated plainly and old postings are flagged',()=>{
  const at=new Date('2026-12-07T10:00:00Z');
  assert.equal(postedLabel({publishedAt:'2026-12-07'},at),'Posted today');
  assert.equal(postedLabel({publishedAt:'2026-12-04'},at),'Posted 3 days ago');
  assert.match(postedLabel({publishedAt:'2025-08-04'},at),/months ago; confirm/);
  assert.equal(postedLabel({publishedAt:''},at),'Posting date not published');
  assert.equal(postedLabel({},at),'Posting date not published');
});

test('new-since-last-visit marks nothing on a first visit and survives storage failure',()=>{
  const memory=new Map();
  const storage={getItem:key=>memory.get(key)??null,setItem:(key,value)=>memory.set(key,value)};
  assert.equal(newSinceLastVisit(storage,['a','b']).size,0);
  assert.deepEqual([...newSinceLastVisit(storage,['a','b','c'])],['c']);
  assert.equal(newSinceLastVisit(storage,['a','b','c']).size,0);
  const broken={getItem(){throw new Error('blocked');},setItem(){throw new Error('blocked');}};
  assert.equal(newSinceLastVisit(broken,['a']).size,0);
  assert.equal(newSinceLastVisit(null,['a']).size,0);
});

test('passed roles leave Discover, can be shown again, and never hide saved ones',()=>{
  const other={...role,id:'b'};
  assert.deepEqual(visibleJobs([role,other],{...filters,passed:{a:'x'}},{},now).map(j=>j.id),['b']);
  assert.equal(visibleJobs([role,other],{...filters,passed:{a:'x'},showPassed:true},{},now).length,2);
  assert.equal(visibleJobs([role,other],{...filters,savedOnly:true,passed:{a:'x'}},{a:true},now).length,1);
});

test('triage progress counts every fresh role in the lane and a decision replaces the previous one',()=>{
  const jobs=[role,{...role,id:'b'},{...role,id:'c'},{...role,id:'g',lane:'international'},{...role,id:'old',lastConfirmedOpenAt:'2026-12-01T00:00:00Z'}];
  let state=decide({},{},'a','save');
  state=decide(state.saved,state.passed,'b','pass');
  assert.deepEqual(triageProgress(jobs,'primary',state.saved,state.passed,now),{total:3,kept:1,skipped:1,reviewed:2,done:false});
  state=decide(state.saved,state.passed,'a','pass');
  assert.equal(state.saved.a,undefined);
  state=decide(state.saved,state.passed,'c','save');
  assert.equal(triageProgress(jobs,'primary',state.saved,state.passed,now).done,true);
  state=decide(state.saved,state.passed,'c','clear');
  assert.equal(triageProgress(jobs,'primary',state.saved,state.passed,now).reviewed,2);
  assert.equal(triageProgress([],'primary',{},{},now).done,false);
  assert.deepEqual(loadPassed(null),{});
  assert.deepEqual(loadPassed({getItem(){throw new Error('blocked');}}),{});
});
