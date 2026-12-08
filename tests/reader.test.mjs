import test from 'node:test';
import assert from 'node:assert/strict';
import {sourceEndpoint,listingFromBlob,loadListing,clearReaderCache,ListingUnavailableError} from '../site/reader.js';
const job={url:'https://jobs.ashbyhq.com/example/role-one',sourceUrl:'https://api.ashbyhq.com/posting-api/job-board/example'};
const blob={jobs:[{jobUrl:job.url,isListed:true,title:'Marketing Manager',descriptionHtml:'<h2>Responsibilities</h2><ul><li>Own campaign measurement.</li></ul>',employmentType:'FullTime',location:'Worldwide',workplaceType:'Remote'}]};
test('reader permits only exact public employer API routes',()=>{
  assert.equal(sourceEndpoint(job.sourceUrl),job.sourceUrl);
  assert.equal(sourceEndpoint(job.sourceUrl+'?includeCompensation=true'),job.sourceUrl+'?includeCompensation=true');
  assert.throws(()=>sourceEndpoint(job.sourceUrl+'?includeCompensation=true&token=private'));
  for(const url of ['https://api.ashbyhq.com.evil.example/posting-api/job-board/example','http://api.ashbyhq.com/posting-api/job-board/example','https://user:secret@api.ashbyhq.com/posting-api/job-board/example','https://api.ashbyhq.com/private','https://api.ashbyhq.com/posting-api/job-board/example?token=private']) assert.throws(()=>sourceEndpoint(url));
});
test('complete description and published terms remain intact',()=>{
  const content=listingFromBlob(job,blob);
  assert.match(content.html,/Responsibilities/);
  assert.ok(content.facts.some(([name,value])=>name==='Employment'&&value==='Full time'));
  assert.throws(()=>listingFromBlob(job,{jobs:[]}),ListingUnavailableError);
  assert.throws(()=>listingFromBlob(job,{jobs:[{...blob.jobs[0],isListed:false}]}));
});
test('reader verifies exact Greenhouse and Lever posting identity',()=>{
  const green={url:'https://job-boards.greenhouse.io/example/jobs/123',sourceUrl:'https://boards-api.greenhouse.io/v1/boards/example/jobs/123'};
  assert.match(listingFromBlob(green,{absolute_url:green.url,content:'Full employer content'}).html,/Full employer/);
  assert.throws(()=>listingFromBlob(green,{absolute_url:green.url+'4',content:'Different role'}));
  const lever={url:'https://jobs.lever.co/example/123',sourceUrl:'https://api.lever.co/v0/postings/example/123'};
  const content=listingFromBlob(lever,{hostedUrl:lever.url,description:'Overview',lists:[{text:'Requirements',content:'<ul><li>Campaign experience</li></ul>'}],additional:'Benefits'});
  assert.match(content.html,/Requirements.*Campaign experience.*Benefits/);
});
test('public requests omit credentials and cache a board without sending candidate facts',async()=>{
  clearReaderCache();let calls=0;
  const fetcher=async(url,options)=>{calls++;assert.equal(url,job.sourceUrl);assert.equal(options.credentials,'omit');assert.equal(options.referrerPolicy,'no-referrer');assert.equal(options.body,undefined);return {ok:true,text:async()=>JSON.stringify(blob)};};
  await Promise.all([loadListing(job,fetcher),loadListing(job,fetcher)]);
  assert.equal(calls,1);
});
test('failed requests can retry without discarding verified research',async()=>{
  clearReaderCache();await assert.rejects(loadListing(job,async()=>({ok:false})));
  const content=await loadListing(job,async()=>({ok:true,text:async()=>JSON.stringify(blob)}));
  assert.ok(content.html);
});

test('custom employer career links retain exact Greenhouse vacancy identity',()=>{
  const green={url:'https://job-boards.greenhouse.io/databricks/jobs/123',sourceUrl:'https://boards-api.greenhouse.io/v1/boards/databricks/jobs/123'};
  assert.equal(listingFromBlob(green,{absolute_url:'https://databricks.com/company/careers/open-positions/job?gh_jid=123',content:'Full employer description'}).html,'Full employer description');
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://databricks.com/company/careers/open-positions/job?gh_jid=124',content:'Wrong role'}));
  assert.throws(()=>listingFromBlob(green,{absolute_url:'https://databricks.com.evil.example/job?gh_jid=123',content:'Wrong host'}));
});

test('scheduled employer descriptions require matching source and fresh evidence',async()=>{
  const url='https://careers.kula.ai/example/123-marketing-manager';
  const listing={url,sourceUrl:url,lastConfirmedOpenAt:new Date().toISOString(),employerDescription:{html:'<p>Full employer description</p>',plain:'Full employer description',facts:[['Location','Chennai']]}};
  assert.equal((await loadListing(listing,()=>{throw new Error('Should use scanned employer evidence');})).facts[0][1],'Chennai');
  await assert.rejects(loadListing({...listing,lastConfirmedOpenAt:'2020-01-01T00:00:00Z'}),/fresh check/);
  await assert.rejects(loadListing({...listing,sourceUrl:'https://evil.example/123'}),/Unapproved/);
});
