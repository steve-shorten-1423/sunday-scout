/* Point-in-time NFL playoff standings. Regular-season games with week < selectedWeek only.
   Works in the browser and in Node. No external data beyond games.csv + teams.csv. */
(function(root){
'use strict';
const ALIAS={LAR:'LA',STL:'LA',SD:'LAC',OAK:'LV',WSH:'WAS',JAC:'JAX'};
const norm=c=>{const u=String(c||'').trim().toUpperCase();return ALIAS[u]||u;};
const num=v=>{if(v===null||v===undefined)return null;const s=String(v).trim();if(s===''||/^(NA|N\/A|NULL)$/i.test(s))return null;const n=Number(s);return Number.isFinite(n)?n:null;};
const FALLBACK_TEAMS=[
  ['ARI','NFC','NFC West'],['ATL','NFC','NFC South'],['CAR','NFC','NFC South'],['CHI','NFC','NFC North'],
  ['DAL','NFC','NFC East'],['DET','NFC','NFC North'],['GB','NFC','NFC North'],['LA','NFC','NFC West'],
  ['MIN','NFC','NFC North'],['NO','NFC','NFC South'],['NYG','NFC','NFC East'],['PHI','NFC','NFC East'],
  ['SEA','NFC','NFC West'],['SF','NFC','NFC West'],['TB','NFC','NFC South'],['WAS','NFC','NFC East'],
  ['BAL','AFC','AFC North'],['BUF','AFC','AFC East'],['CIN','AFC','AFC North'],['CLE','AFC','AFC North'],
  ['DEN','AFC','AFC West'],['HOU','AFC','AFC South'],['IND','AFC','AFC South'],['JAX','AFC','AFC South'],
  ['KC','AFC','AFC West'],['LAC','AFC','AFC West'],['LV','AFC','AFC West'],['MIA','AFC','AFC East'],
  ['NE','AFC','AFC East'],['NYJ','AFC','AFC East'],['PIT','AFC','AFC North'],['TEN','AFC','AFC South']
];

function seasonShape(season){
  const y=+season;
  if(y>=2021)return {weeks:18,games:17,spots:7,lateWeek:13,stakesWeek:15};
  if(y===2020)return {weeks:17,games:16,spots:7,lateWeek:12,stakesWeek:14};
  return {weeks:17,games:16,spots:6,lateWeek:12,stakesWeek:14};
}
function winValue(t){return t.w+0.5*t.t;}
function gamesBehind(leader,team){
  if(!leader||!team)return 0;
  return ((leader.w-team.w)+(team.l-leader.l))/2;
}
function pct(w,l,t){const g=w+l+t;return g?(w+0.5*t)/g:0;}
function recText(t){return t.t?`${t.w}-${t.l}-${t.t}`:`${t.w}-${t.l}`;}

function teamDirectory(rows){
  const map=new Map();
  for(const [abbr,conf,div] of FALLBACK_TEAMS)map.set(abbr,{abbr,conf,div});
  for(const r of rows||[]){
    const abbr=norm(r.team_abbr||r.abbr);
    const conf=String(r.team_conf||r.conf||'').trim();
    const div=String(r.team_division||r.div||'').trim();
    if(!abbr||!conf||!div)continue;
    if(!FALLBACK_TEAMS.some(t=>t[0]===abbr))continue;
    map.set(abbr,{abbr,conf,div});
  }
  return map;
}

function emptyTeam(info){
  return {team:info.abbr,conf:info.conf,div:info.div,w:0,l:0,t:0,pf:0,pa:0,gp:0,
    games:[],opponents:[],divW:0,divL:0,divT:0,confW:0,confL:0,confT:0};
}

function applyGame(home,away,hs,as,week){
  home.gp++;away.gp++;home.pf+=hs;home.pa+=as;away.pf+=as;away.pa+=hs;
  const result=hs>as?'W':hs<as?'L':'T';
  const awayRes=result==='W'?'L':result==='L'?'W':'T';
  home.games.push({opp:away.team,week,pf:hs,pa:as,result,conf:away.conf===home.conf,div:away.div===home.div});
  away.games.push({opp:home.team,week,pf:as,pa:hs,result:awayRes,conf:away.conf===home.conf,div:away.div===home.div});
  home.opponents.push(away.team);away.opponents.push(home.team);
  if(result==='W'){home.w++;away.l++;}else if(result==='L'){home.l++;away.w++;}else{home.t++;away.t++;}
  if(home.div===away.div){
    if(result==='W'){home.divW++;away.divL++;}else if(result==='L'){home.divL++;away.divW++;}else{home.divT++;away.divT++;}
  }
  if(home.conf===away.conf){
    if(result==='W'){home.confW++;away.confL++;}else if(result==='L'){home.confL++;away.confW++;}else{home.confT++;away.confT++;}
  }
}

function recordVs(team,opps){
  let w=0,l=0,t=0,pf=0,pa=0,n=0;
  const set=opps instanceof Set?opps:new Set(opps);
  for(const g of team.games){if(!set.has(g.opp))continue;n++;pf+=g.pf;pa+=g.pa;if(g.result==='W')w++;else if(g.result==='L')l++;else t++;}
  return {w,l,t,n,pf,pa,pct:pct(w,l,t),net:pf-pa};
}
function h2h(a,b){return recordVs(a,[b.team]);}
function commonOpponents(teams){
  if(!teams.length)return [];
  let common=null;
  for(const t of teams){
    const set=new Set(t.opponents);
    common=common?new Set([...common].filter(x=>set.has(x))):set;
  }
  const ids=new Set(teams.map(t=>t.team));
  return [...(common||[])].filter(x=>!ids.has(x));
}
function strength(team,byTeam,victoryOnly){
  let wins=0,games=0;
  for(const g of team.games){
    if(victoryOnly&&g.result!=='W')continue;
    const opp=byTeam.get(g.opp);if(!opp)continue;
    wins+=opp.w+0.5*opp.t;games+=opp.gp;
  }
  return games?wins/games:0;
}
function rankValue(values,team,high){
  const v=values.get(team);let better=0;
  for(const o of values.values()){if(high?o>v+1e-12:o<v-1e-12)better++;}
  return better+1;
}

function attachRates(teams,byTeam){
  const confPf=new Map(),confPa=new Map(),allPf=new Map(),allPa=new Map();
  for(const t of teams){allPf.set(t.team,t.pf);allPa.set(t.team,t.pa);}
  for(const conf of ['AFC','NFC']){
    const group=teams.filter(t=>t.conf===conf);
    for(const t of group){confPf.set(t.team,t.pf);confPa.set(t.team,t.pa);}
    for(const t of group){
      t.sov=strength(t,byTeam,true);
      t.sos=strength(t,byTeam,false);
      t.net=t.pf-t.pa;
      t.pct=pct(t.w,t.l,t.t);
      t.divPct=pct(t.divW,t.divL,t.divT);
      t.confPct=pct(t.confW,t.confL,t.confT);
      t.confPtsRank=rankValue(confPf,t.team,true)+rankValue(confPa,t.team,false);
      t.allPtsRank=rankValue(allPf,t.team,true)+rankValue(allPa,t.team,false);
    }
  }
}

function uniqueBest(cands,scoreFn,higher=true){
  let best=null,bestScore=null,tied=[];
  for(const t of cands){
    const s=scoreFn(t);
    if(best===null||(higher?s>bestScore+1e-12:s<bestScore-1e-12)){best=t;bestScore=s;tied=[t];}
    else if(Math.abs(s-bestScore)<=1e-12)tied.push(t);
  }
  return {best:tied.length===1?tied[0]:null,tied,score:bestScore};
}

function restart(cands,kind,ctx){
  if(cands.length<=1)return cands.slice();
  if(cands.length===2)return kind==='div'?rankDivisionTwo(cands,ctx):rankConfTwo(cands,ctx);
  return kind==='div'?rankDivisionMany(cands,ctx):rankConfMany(cands,ctx);
}

function applyStep(cands,scoreFn,higher,kind,ctx){
  const {best,tied}=uniqueBest(cands,scoreFn,higher);
  if(best){
    const rest=cands.filter(t=>t!==best);
    return [best,...restart(rest,kind,ctx)];
  }
  if(tied.length&&tied.length<cands.length){
    const winners=restart(tied,kind,ctx);
    const rest=cands.filter(t=>!tied.includes(t));
    return [...winners,...restart(rest,kind,ctx)];
  }
  return null;
}

function netCommon(team,cands){
  const opps=commonOpponents(cands);
  return recordVs(team,opps).net;
}
function confNet(team){
  let n=0;for(const g of team.games)if(g.conf)n+=g.pf-g.pa;return n;
}

function rankDivisionTwo(pair,ctx){
  const [a,b]=pair;
  const steps=[
    ()=>{const r=h2h(a,b);if(r.n&&r.pct!==0.5)return r.pct>0.5?[a,b]:[b,a];return null;},
    ()=>applyStep(pair,t=>t.divPct,true,'div',ctx),
    ()=>{const opps=commonOpponents(pair);if(opps.length<1)return null;return applyStep(pair,t=>recordVs(t,opps).pct,true,'div',ctx);},
    ()=>applyStep(pair,t=>t.confPct,true,'div',ctx),
    ()=>applyStep(pair,t=>t.sov,true,'div',ctx),
    ()=>applyStep(pair,t=>t.sos,true,'div',ctx),
    ()=>applyStep(pair,t=>t.confPtsRank,false,'div',ctx),
    ()=>applyStep(pair,t=>t.allPtsRank,false,'div',ctx),
    ()=>{const opps=commonOpponents(pair);if(!opps.length)return null;return applyStep(pair,t=>recordVs(t,opps).net,true,'div',ctx);},
    ()=>applyStep(pair,t=>t.net,true,'div',ctx),
    ()=>pair.slice().sort((x,y)=>x.team.localeCompare(y.team))
  ];
  for(const step of steps){const out=step();if(out)return out;}
  return pair.slice();
}

function rankDivisionMany(cands,ctx){
  const ids=cands.map(t=>t.team);
  const steps=[
    ()=>applyStep(cands,t=>recordVs(t,ids).pct,true,'div',ctx),
    ()=>applyStep(cands,t=>t.divPct,true,'div',ctx),
    ()=>{const opps=commonOpponents(cands);if(!opps.length)return null;return applyStep(cands,t=>recordVs(t,opps).pct,true,'div',ctx);},
    ()=>applyStep(cands,t=>t.confPct,true,'div',ctx),
    ()=>applyStep(cands,t=>t.sov,true,'div',ctx),
    ()=>applyStep(cands,t=>t.sos,true,'div',ctx),
    ()=>applyStep(cands,t=>t.confPtsRank,false,'div',ctx),
    ()=>applyStep(cands,t=>t.allPtsRank,false,'div',ctx),
    ()=>applyStep(cands,t=>netCommon(t,cands),true,'div',ctx),
    ()=>applyStep(cands,t=>t.net,true,'div',ctx),
    ()=>cands.slice().sort((x,y)=>x.team.localeCompare(y.team))
  ];
  for(const step of steps){const out=step();if(out)return out;}
  return cands.slice();
}

function sweepWinner(cands){
  for(const t of cands){
    const others=cands.filter(x=>x!==t);
    let beatAll=true,lostAll=true,playedAll=true;
    for(const o of others){const r=h2h(t,o);if(!r.n){playedAll=false;break;}if(r.pct<=0.5)beatAll=false;if(r.pct>=0.5)lostAll=false;}
    if(!playedAll)continue;
    if(beatAll)return {team:t,kind:'beat'};
    if(lostAll)return {team:t,kind:'lost'};
  }
  return null;
}

function rankConfTwo(pair,ctx){
  const [a,b]=pair;
  if(a.div===b.div)return rankDivisionTwo(pair,ctx);
  const steps=[
    ()=>{const r=h2h(a,b);if(r.n&&r.pct!==0.5)return r.pct>0.5?[a,b]:[b,a];return null;},
    ()=>applyStep(pair,t=>t.confPct,true,'conf',ctx),
    ()=>{const opps=commonOpponents(pair);if(opps.length<4)return null;return applyStep(pair,t=>recordVs(t,opps).pct,true,'conf',ctx);},
    ()=>applyStep(pair,t=>t.sov,true,'conf',ctx),
    ()=>applyStep(pair,t=>t.sos,true,'conf',ctx),
    ()=>applyStep(pair,t=>t.confPtsRank,false,'conf',ctx),
    ()=>applyStep(pair,t=>t.allPtsRank,false,'conf',ctx),
    ()=>applyStep(pair,t=>confNet(t),true,'conf',ctx),
    ()=>applyStep(pair,t=>t.net,true,'conf',ctx),
    ()=>pair.slice().sort((x,y)=>x.team.localeCompare(y.team))
  ];
  for(const step of steps){const out=step();if(out)return out;}
  return pair.slice();
}

function rankConfMany(cands,ctx){
  const byDiv=new Map();
  for(const t of cands){if(!byDiv.has(t.div))byDiv.set(t.div,[]);byDiv.get(t.div).push(t);}
  let pool=cands.slice();
  if([...byDiv.values()].some(g=>g.length>1)){
    pool=[];
    for(const group of byDiv.values()){
      const ranked=group.length===1?group:restart(group,'div',ctx);
      pool.push(ranked[0]);
    }
  }
  if(pool.length===1){
    const winner=pool[0];
    return [winner,...restart(cands.filter(t=>t!==winner),'conf',ctx)];
  }
  if(pool.length===2){
    const ordered=rankConfTwo(pool,ctx);
    const winner=ordered[0];
    return [winner,...restart(cands.filter(t=>t!==winner),'conf',ctx)];
  }
  const steps=[
    ()=>{
      const sweep=sweepWinner(pool);
      if(!sweep)return null;
      if(sweep.kind==='beat')return [sweep.team,...restart(cands.filter(t=>t!==sweep.team),'conf',ctx)];
      const rest=restart(pool.filter(t=>t!==sweep.team),'conf',ctx);
      const leftover=cands.filter(t=>t!==sweep.team&&!pool.includes(t));
      return [...rest,...restart([sweep.team,...leftover],'conf',ctx)];
    },
    ()=>applyStep(pool,t=>t.confPct,true,'conf',ctx),
    ()=>{const opps=commonOpponents(pool);if(opps.length<4)return null;return applyStep(pool,t=>recordVs(t,opps).pct,true,'conf',ctx);},
    ()=>applyStep(pool,t=>t.sov,true,'conf',ctx),
    ()=>applyStep(pool,t=>t.sos,true,'conf',ctx),
    ()=>applyStep(pool,t=>t.confPtsRank,false,'conf',ctx),
    ()=>applyStep(pool,t=>t.allPtsRank,false,'conf',ctx),
    ()=>applyStep(pool,t=>confNet(t),true,'conf',ctx),
    ()=>applyStep(pool,t=>t.net,true,'conf',ctx),
    ()=>{
      const ordered=pool.slice().sort((x,y)=>x.team.localeCompare(y.team));
      const winner=ordered[0];
      return [winner,...restart(cands.filter(t=>t!==winner),'conf',ctx)];
    }
  ];
  for(const step of steps){
    const out=step();
    if(!out)continue;
    if(out.length===cands.length)return out;
    const winner=out[0];
    return [winner,...restart(cands.filter(t=>t!==winner),'conf',ctx)];
  }
  return cands.slice();
}

function rankGroup(cands,kind,ctx){
  if(cands.length<=1)return cands.slice();
  const byPct=new Map();
  for(const t of cands){const k=t.pct.toFixed(6);if(!byPct.has(k))byPct.set(k,[]);byPct.get(k).push(t);}
  const keys=[...byPct.keys()].sort((a,b)=>b-a);
  const out=[];
  for(const k of keys)out.push(...restart(byPct.get(k),kind,ctx));
  return out;
}

function remainingGames(schedule,season,week,team){
  let n=0;
  for(const g of schedule){
    if(g.season!==season||g.week<week)continue;
    if(g.h===team||g.a===team)n++;
  }
  return n;
}

function classifyStatus(team,confTeams,spots,late){
  const others=confTeams.filter(t=>t.team!==team.team);
  const maxWV=winValue(team)+team.gamesRemaining;
  const minWV=winValue(team);
  const seasonOver=team.gamesRemaining===0;
  const aheadNow=others.filter(t=>winValue(t)>maxWV).length;
  const leader=team.divRank===1?team:(team.divMates.find(m=>m.divRank===1)||team.divMates[0]);
  const leaderWV=leader?winValue(leader):winValue(team);
  const canCatchDiv=team.divRank===1||(!seasonOver&&maxWV+1e-9>=leaderWV);
  const divAlive=seasonOver?team.divRank===1:maxWV+1e-9>=leaderWV;
  const wcAlive=seasonOver?team.seed<=spots:aheadNow<spots;
  const eliminated=seasonOver?team.seed>spots:(!divAlive&&!wcAlive);
  const canReach=others.filter(t=>winValue(t)+t.gamesRemaining+1e-9>=minWV).length;
  const clinchedDiv=seasonOver?team.divRank===1:team.divMates.every(m=>winValue(m)+m.gamesRemaining<minWV-1e-9);
  const clinched=seasonOver?team.seed<=spots:(clinchedDiv||canReach<spots);
  const clinchedOne=seasonOver?team.seed===1:(clinchedDiv&&others.every(t=>winValue(t)+t.gamesRemaining<minWV-1e-9));
  let locked=false,lockedOne=false;
  if(clinchedOne){locked=true;lockedOne=true;}
  else if(seasonOver&&clinched){locked=true;}
  else if(team.gamesRemaining<=1&&clinched){
    const better=confTeams.filter(t=>t.seed<team.seed);
    const worse=confTeams.filter(t=>t.seed>team.seed);
    const cannotDrop=worse.every(t=>winValue(t)+t.gamesRemaining<minWV-1e-9);
    const cannotClimb=better.every(t=>winValue(t)>maxWV+1e-9);
    if(cannotDrop&&cannotClimb)locked=true;
  }
  let status='early',label='';
  if(!late){status='early';label='';}
  else if(lockedOne){status='locked';label='Locked #1';}
  else if(locked){status='locked';label='Locked seed';}
  else if(eliminated){status='eliminated';label='Eliminated';}
  else if(clinched){status='clinched';label=clinchedDiv?'Clinched division':'Clinched';}
  else if(team.seed<=spots){status='in_playoffs';label='In playoffs';}
  else {status='in_hunt';label='In hunt';}
  const fightingBye=!clinchedOne&&(team.seed===1||others.some(t=>t.seed===1&&winValue(team)+team.gamesRemaining+1e-9>=winValue(t)));
  const fightingDiv=!clinchedDiv&&divAlive;
  const fightingBerth=!clinched&&!eliminated;
  const urgent=!eliminated&&!locked&&(fightingBerth||fightingDiv||fightingBye||(!locked&&team.gamesRemaining>0&&clinched));
  return {eliminated,clinched,clinchedDiv,clinchedOne,locked,lockedOne,status,label,urgent:!!urgent&&!eliminated&&!locked,
    fightingBerth,fightingDiv,fightingBye,canCatchDiv,maxWins:team.w+team.gamesRemaining,minWins:team.w};
}

function create(input){
  input=input||{};
  const dir=teamDirectory(input.teams);
  const schedule=[];
  for(const g of input.games||[]){
    if(String(g.game_type||'REG')!=='REG')continue;
    const season=+g.season,week=+g.week;if(!season||!week)continue;
    const hs=num(g.home_score),as=num(g.away_score);
    schedule.push({season,week,h:norm(g.home_team),a:norm(g.away_team),hs,as,played:hs!==null&&as!==null});
  }
  const cache=new Map();

  function snapshot(season,week){
    season=+season;week=+week;
    const key=season+'|'+week;if(cache.has(key))return cache.get(key);
    const shape=seasonShape(season);
    const byTeam=new Map();
    for(const info of dir.values())byTeam.set(info.abbr,emptyTeam(info));
    for(const g of schedule){
      if(g.season!==season||g.week>=week||!g.played)continue;
      const home=byTeam.get(g.h),away=byTeam.get(g.a);if(!home||!away)continue;
      applyGame(home,away,g.hs,g.as,g.week);
    }
    const teams=[...byTeam.values()];
    attachRates(teams,byTeam);
    const ctx={byTeam};
    for(const t of teams)t.gamesRemaining=remainingGames(schedule,season,week,t.team);
    const conferences={};
    for(const conf of ['AFC','NFC']){
      const confTeams=teams.filter(t=>t.conf===conf);
      const divisions={};
      const winners=[];
      for(const div of [...new Set(confTeams.map(t=>t.div))].sort()){
        const members=confTeams.filter(t=>t.div===div);
        const ranked=rankGroup(members,'div',ctx);
        ranked.forEach((t,i)=>{t.divRank=i+1;t.divMates=ranked.filter(x=>x!==t);});
        divisions[div]=ranked;
        winners.push(ranked[0]);
      }
      const seededWinners=rankGroup(winners,'conf',ctx);
      const rest=confTeams.filter(t=>!seededWinners.includes(t));
      const seededRest=rankGroup(rest,'conf',ctx);
      const order=[...seededWinners,...seededRest];
      order.forEach((t,i)=>{t.seed=i+1;t.playoffSeed=i<shape.spots?i+1:null;});
      const last=order[shape.spots-1];
      const late=week>=shape.lateWeek;
      for(const t of order){
        const leader=divisions[t.div][0];
        t.gamesBehindDivision=Math.max(0,gamesBehind(leader,t));
        t.gamesBehindWildCard=gamesBehind(last,t);
        t.record=recText(t);
        Object.assign(t,classifyStatus(t,order,shape.spots,late));
        t.lateSeason=late;
        t.lastSpot=shape.spots;
      }
      conferences[conf]={order,divisions,lastSpot:last,spots:shape.spots};
    }
    const out={season,week,shape,teams:Object.fromEntries(teams.map(t=>[t.team,t])),conferences,
      lateSeason:week>=shape.lateWeek,stakesActive:week>=shape.stakesWeek&&week<=shape.weeks};
    cache.set(key,out);return out;
  }

  function team(season,week,code){
    const snap=snapshot(season,week);
    return snap.teams[norm(code)]||null;
  }

  function stakesFor(season,week,home,away){
    const snap=snapshot(season,week);
    const H=snap.teams[norm(home)],A=snap.teams[norm(away)];
    if(!snap.stakesActive||!H||!A)return {active:false,adj:0,note:'',home:H,away:A,kind:null};
    const urg=t=>t.urgent?2:t.eliminated||t.locked?0:1;
    const hu=urg(H),au=urg(A);
    return {active:true,home:H,away:A,homeUrgency:hu,awayUrgency:au,adj:0,note:'',kind:null};
  }

  return {snapshot,team,stakesFor,seasonShape,norm};
}

function formatGb(gb){
  if(gb===null||gb===undefined||!Number.isFinite(gb))return '';
  const n=Math.round(gb*10)/10;
  if(Math.abs(n)<0.05)return '0 GB';
  return (Number.isInteger(n)?String(n):n.toFixed(1))+' GB';
}

function displayLine(info,week){
  if(!info||week<=1)return {text:'—',tip:'Standings begin after Week 1.',status:'none'};
  const seed=`${info.conf} #${info.seed}`;
  if(!info.lateSeason)return {text:seed,tip:tooltip(info),status:'seed'};
  let extra=info.label;
  if(info.status==='in_hunt'){
    extra+=info.gamesBehindWildCard>0.05?` (${formatGb(info.gamesBehindWildCard)})`:' (tied)';
  }else if((info.status==='in_playoffs'||info.status==='clinched')&&info.gamesBehindDivision>0.05){
    extra+=` (${formatGb(info.gamesBehindDivision)} div)`;
  }
  return {text:`${seed} · ${extra}`,tip:tooltip(info),status:info.status};
}

function tooltip(info){
  if(!info)return '';
  const bits=[
    `${info.conf} seed #${info.seed} · ${info.div} #${info.divRank}`,
    `Record ${info.record} · ${info.gamesRemaining} game${info.gamesRemaining===1?'':'s'} remaining`,
    `Division: ${info.gamesBehindDivision?formatGb(info.gamesBehindDivision)+' behind leader':'division leader'}`,
    `Last playoff spot (#${info.lastSpot}): ${info.gamesBehindWildCard>0.05?formatGb(info.gamesBehindWildCard)+' behind':info.gamesBehindWildCard<-0.05?formatGb(-info.gamesBehindWildCard)+' ahead':'tied'}`
  ];
  if(info.label)bits.push('Status: '+info.label);
  return bits.join(' · ');
}

const api={create,seasonShape,displayLine,tooltip,formatGb,norm};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.ScoutPlayoffs=api;
})(typeof globalThis!=='undefined'?globalThis:this);
