/* Sunday Scout pick model (v4). Plain JavaScript, no dependencies, works in the browser and in Node.
   Everything is computed from free nflverse data: games.csv, teams.csv, team-week stats, injury reports.
   Only information available BEFORE a game is used (games from earlier weeks, the injury report at/before that week, rest days). */
(function(root){
'use strict';
const Playoffs=(typeof module!=='undefined'&&module.exports)?require('./playoffs.js'):root.ScoutPlayoffs;
const ALIAS={LAR:'LA',STL:'LA',SD:'LAC',OAK:'LV',WSH:'WAS',JAC:'JAX'};
const norm=c=>{const u=String(c||'').trim().toUpperCase();return ALIAS[u]||u;};
const num=v=>{if(v===null||v===undefined)return null;const s=String(v).trim();if(s===''||/^(NA|N\/A|NULL)$/i.test(s))return null;const n=Number(s);return Number.isFinite(n)?n:null;};
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));

/* ---- Tunable settings (kept few and explainable) ---- */
const DEFAULTS={
  hfa:1.5,            // home-field advantage in points (0 at neutral sites)
  wScore:0.7,         // weight on opponent-adjusted scoring-margin rating
  wEff:0.3,           // weight on yards-per-play efficiency rating
  pointsPerYpp:10,    // 1.0 yards/play of net efficiency margin ~ this many points of scoring margin
  decay:0.93,         // each week back counts 7% less ("recent games count somewhat more")
  offseasonGap:12,     // extra weeks of decay between last season and this one
  ridge:5,            // shrink ratings toward average (equal to this many weeks of "average" results)
  ridgeEff:5,
  marginCap:24,       // blowouts are capped so one 40-point game doesn't swamp a rating
  toCoef:1.0,         // points per net turnover per game AFTER heavy shrinkage
  toRidge:8,          // turnover rates are shrunk hard toward zero (adds this many weeks of zero)
  restPerDay:0.25, restCap:1.0,   // rest vs. a normal 7 days; capped at 1 pt per team
  travelMax:0.6, travelMiles:2500, westEastEarly:0.4,
  travelCapTotal:1.5, // rest + travel together never move the line more than this
  qbOut:4.0, qbDoubtful:3.0, qbQuestionable:0.6,
  injCap:2.0, injStaleWeight:0.5,
  windHigh:20, windMid:15, windHighShrink:0.12, windMidShrink:0.06, precipShrink:0.06, weatherShrinkCap:0.15,
  stakesElim:0.8, stakesLocked:0.5, // late-season playoff urgency; 2018–2025 backtest
  leanMin:1.5, pickMin:3, strongMin:5
};
const POS_W={QB:0.2,RB:0.15,FB:0,WR:0.2,TE:0.15,T:0.25,G:0.25,C:0.25,OL:0.25,OT:0.25,DE:0.25,DT:0.25,DL:0.25,EDGE:0.25,OLB:0.2,LB:0.15,ILB:0.15,MLB:0.15,CB:0.25,S:0.15,SS:0.15,FS:0.15,DB:0.2,K:0,P:0,LS:0};
const STATUS_W={out:1,doubtful:0.8,questionable:0.15};

function haversine(a,b){const R=3958.8,t=x=>x*Math.PI/180;const dLat=t(b.lat-a.lat),dLon=t(b.lon-a.lon);const s=Math.sin(dLat/2)**2+Math.cos(t(a.lat))*Math.cos(t(b.lat))*Math.sin(dLon/2)**2;return 2*R*Math.asin(Math.sqrt(s));}
function ord(n){const s=['th','st','nd','rd'],v=n%100;return n+(s[(v-20)%10]||s[v]||s[0]);}
function signed(x){const r=Math.round(x*10)/10;return (r>0?'+':'')+(Number.isInteger(r)?r.toFixed(1):r.toFixed(1));}

function create(input){
  const cfg=Object.assign({},DEFAULTS,input.config||{});
  const stadiums=input.stadiums||{};
  const names=input.teamNames||{};
  const nameOf=c=>names[c]||c;
  const nick=c=>{const n=nameOf(c);const p=String(n).split(' ');return p[p.length-1];};
  const playoffs=Playoffs?Playoffs.create({games:input.games,teams:input.teams||[]}):null;

  /* ---- 1. completed regular-season games, plus the full schedule for lookups ---- */
  const allGames=[];const completed=[];
  for(const g of input.games){
    if(g.game_type!=='REG')continue;
    const season=+g.season,week=+g.week;if(!season||!week)continue;
    const hs=num(g.home_score),as=num(g.away_score);
    const o={id:g.game_id,season,week,h:norm(g.home_team),a:norm(g.away_team),hs,as,
      margin:(hs!==null&&as!==null)?hs-as:null,neutral:g.location==='Neutral',line:num(g.spread_line),total:num(g.total_line),
      hrest:num(g.home_rest),arest:num(g.away_rest),hqb:g.home_qb_id||'',aqb:g.away_qb_id||'',roof:String(g.roof||'').toLowerCase(),
      wind:num(g.wind),temp:num(g.temp),gameday:g.gameday||'',gametime:g.gametime||'',raw:g};
    allGames.push(o);if(o.margin!==null)completed.push(o);
  }
  const idx=(s,w)=>s*100+w;
  const gameById=new Map(allGames.map(g=>[g.id,g]));
  completed.sort((x,y)=>idx(x.season,x.week)-idx(y.season,y.week)||String(x.gameday).localeCompare(String(y.gameday)));

  /* ---- 2. team-game efficiency from team-week stats ---- */
  const tg=new Map(); // season|week|team -> {plays,yds,giv,opp}
  for(const sKey of Object.keys(input.stats||{})){
    for(const r of input.stats[sKey]||[]){
      const st=String(r.season_type||'REG').toUpperCase();if(st!=='REG')continue;
      const plays=(num(r.attempts)||0)+(num(r.sacks_suffered)||0)+(num(r.carries)||0);if(!plays)continue;
      const yds=(num(r.passing_yards)||0)-Math.abs(num(r.sack_yards_lost)||0)+(num(r.rushing_yards)||0);
      let giv=num(r.fumbles_lost_total);if(giv===null)giv=(num(r.rushing_fumbles_lost)||0)+(num(r.receiving_fumbles_lost)||0)+(num(r.sack_fumbles_lost)||0);
      giv+=(num(r.passing_interceptions)||0);
      tg.set(+r.season+'|'+(+r.week)+'|'+norm(r.team),{plays,yds,giv,opp:norm(r.opponent_team)});
    }
  }

  /* ---- 3. injury reports ---- */
  const injBy=new Map(); // season|team -> Map(week -> rows)
  for(const sKey of Object.keys(input.injuries||{})){
    for(const r of input.injuries[sKey]||[]){
      if(String(r.game_type||'REG').toUpperCase()!=='REG')continue;
      const k=+r.season+'|'+norm(r.team);let m=injBy.get(k);if(!m){m=new Map();injBy.set(k,m);}
      const w=+r.week;if(!m.has(w))m.set(w,[]);m.get(w).push(r);
    }
  }
  function injuryReport(season,team,week){const m=injBy.get(season+'|'+team);if(!m)return {week:null,rows:[]};let best=null;for(const w of m.keys())if(w<=week&&(best===null||w>best))best=w;return best===null?{week:null,rows:[]}:{week:best,rows:m.get(best)};}

  /* ---- 4. ratings as of the start of (season, week) ---- */
  const ratingCache=new Map();
  function ratingsAsOf(season,week){
    const key=season+'|'+week;if(ratingCache.has(key))return ratingCache.get(key);
    const obs=[];
    for(const g of completed){
      if(g.season<season-1||g.season>season)continue;
      if(g.season===season&&g.week>=week)continue;
      const age=g.season===season?(week-g.week):(week+(18-g.week)+cfg.offseasonGap);
      obs.push({g,w:Math.pow(cfg.decay,age)});
    }
    const teams=new Set();for(const o of obs){teams.add(o.g.h);teams.add(o.g.a);}
    const S={},OFF={},DEF={},TO={};
    for(const t of teams){S[t]=0;OFF[t]=0;DEF[t]=0;TO[t]=0;}
    // (a) scoring margin, opponent-adjusted (iterative ridge least squares)
    for(let it=0;it<60;it++){
      const num_={},den={};for(const t of teams){num_[t]=0;den[t]=0;}
      for(const o of obs){const g=o.g;const m=clamp(g.margin,-cfg.marginCap,cfg.marginCap)-(g.neutral?0:cfg.hfa);
        num_[g.h]+=o.w*(m+S[g.a]);den[g.h]+=o.w;num_[g.a]+=o.w*(-m+S[g.h]);den[g.a]+=o.w;}
      let mean=0,n=0;const next={};for(const t of teams){next[t]=num_[t]/(den[t]+cfg.ridge);mean+=next[t];n++;}
      mean/=Math.max(n,1);for(const t of teams)S[t]=next[t]-mean;
    }
    // (b) yards-per-play efficiency (offense and defense separately), opponent-adjusted
    const eo=[];let sumY=0,sumW=0;
    for(const o of obs){const g=o.g;const a=tg.get(g.season+'|'+g.week+'|'+g.h),b=tg.get(g.season+'|'+g.week+'|'+g.a);if(!a||!b)continue;
      const yh=a.yds/a.plays,ya=b.yds/b.plays;eo.push({g,w:o.w,yh,ya});sumY+=o.w*(yh+ya);sumW+=2*o.w;}
    const mu=sumW?sumY/sumW:5.3;
    for(let it=0;it<60;it++){
      const no={},nd={},d={};for(const t of teams){no[t]=0;nd[t]=0;d[t]=0;}
      for(const e of eo){const g=e.g;
        no[g.h]+=e.w*(e.yh-mu+DEF[g.a]);nd[g.a]+=e.w*(e.yh-mu-OFF[g.h]);d[g.h]+=e.w;
        no[g.a]+=e.w*(e.ya-mu+DEF[g.h]);nd[g.h]+=e.w*(e.ya-mu-OFF[g.a]);d[g.a]+=e.w;}
      let mo=0,md=0,n=0;const O2={},D2={};for(const t of teams){O2[t]=no[t]/(d[t]+cfg.ridgeEff);D2[t]=nd[t]/(d[t]+cfg.ridgeEff);mo+=O2[t];md+=D2[t];n++;}
      mo/=Math.max(n,1);md/=Math.max(n,1);for(const t of teams){OFF[t]=O2[t]-mo;DEF[t]=D2[t]-md;}
    }
    // (c) turnover margin per game, weighted and shrunk hard toward zero
    const tn={},td={};for(const t of teams){tn[t]=0;td[t]=0;}
    for(const e of eo){const g=e.g;const a=tg.get(g.season+'|'+g.week+'|'+g.h),b=tg.get(g.season+'|'+g.week+'|'+g.a);
      tn[g.h]+=e.w*(b.giv-a.giv);td[g.h]+=e.w;tn[g.a]+=e.w*(a.giv-b.giv);td[g.a]+=e.w;}
    for(const t of teams)TO[t]=tn[t]/(td[t]+cfg.toRidge);
    const out={S,OFF,DEF,TO,teams:[...teams],games:obs.length,mu};
    // ranks of yards-per-play (1 = best) for plain-English reasons
    const list=[...teams];const rk=(f,hi)=>{const r={};for(const t of list){let b=0;for(const o of list)if(hi?f(o)>f(t)+1e-9:f(o)<f(t)-1e-9)b++;r[t]=b+1;}return r;};
    out.rankOff=rk(t=>OFF[t],true);out.rankDef=rk(t=>DEF[t],false);out.rankS=rk(t=>S[t],true);
    ratingCache.set(key,out);return out;
  }

  /* ---- 5. QB identity: the starter with the most starts in the team's last 17 games before this one ---- */
  function qbInfo(team,season,week){
    const prior=[];for(const g of completed){if(g.season<season-1)continue;if(g.season>season||(g.season===season&&g.week>=week))continue;if(g.h===team)prior.push({id:g.hqb,i:idx(g.season,g.week)});else if(g.a===team)prior.push({id:g.aqb,i:idx(g.season,g.week)});}
    prior.sort((a,b)=>a.i-b.i);const last=prior.slice(-17);if(!last.length)return {id:null,missedRecent:0};
    const c={};for(const p of last)if(p.id)c[p.id]=(c[p.id]||0)+1;
    let best=null;for(const k in c)if(best===null||c[k]>c[best])best=k;
    const l3=last.slice(-3);const missed=l3.length?l3.filter(p=>p.id!==best).length/l3.length:0;
    return {id:best,missedRecent:missed};
  }
  function injuryPenalty(team,season,week){
    const rep=injuryReport(season,team,week);const stale=rep.week!==null&&rep.week<week;const fresh=stale?cfg.injStaleWeight:1;
    const q=qbInfo(team,season,week);let qb=0,qbNote='';let other=0;const flagged=[];
    for(const r of rep.rows){
      const st=String(r.report_status||'').trim().toLowerCase();if(!STATUS_W[st])continue;
      const pos=String(r.position||'').toUpperCase();const name=r.full_name||((r.first_name||'')+' '+(r.last_name||'')).trim();
      if(pos==='QB'&&q.id&&r.gsis_id===q.id){
        const base=st==='out'?cfg.qbOut:st==='doubtful'?cfg.qbDoubtful:cfg.qbQuestionable;
        qb=Math.max(qb,base*(1-0.6*q.missedRecent)*fresh);qbNote=name+' ('+st+')';
      }else{
        const w=(POS_W[pos]!==undefined?POS_W[pos]:0.15)*STATUS_W[st];if(w>0){other+=w;if(st==='out'&&w>=0.2)flagged.push(name+' ('+pos+')');}
      }
    }
    other=Math.min(cfg.injCap,other)*fresh;
    return {qb,qbNote,other,flagged:flagged.slice(0,3),reportWeek:rep.week,stale};
  }

  /* ---- 6. one game ---- */
  function restAdj(r){if(r===null||r===undefined)return 0;return clamp(cfg.restPerDay*(r-7),-cfg.restCap,cfg.restCap);}
  function travelAdj(g){ // negative = bad for the away team (points toward home are positive)
    if(g.neutral)return 0;const A=stadiums[g.a],H=stadiums[g.h];if(!A||!H)return 0;
    const miles=haversine(A,H);let p=Math.min(cfg.travelMax,cfg.travelMax*miles/cfg.travelMiles);
    const hour=(String(g.gametime).match(/^(\d{1,2})/)||[])[1];
    if(H.lon-A.lon>=25&&hour!==undefined&&+hour<=13)p+=cfg.westEastEarly; // west-coast team, early East-coast kickoff
    return p;
  }
  function weatherInfo(g,wx){ // wx: optional {wind,precip} (forecast); past games fall back to recorded wind
    if(g.roof==='dome'||g.roof==='closed')return {shrink:0,note:''};
    const wind=wx&&wx.wind!==null&&wx.wind!==undefined?wx.wind:(g.margin!==null?g.wind:null);
    let s=0;const bits=[];
    if(wind!==null&&wind!==undefined){if(wind>=cfg.windHigh){s+=cfg.windHighShrink;bits.push('wind '+Math.round(wind)+' mph');}else if(wind>=cfg.windMid){s+=cfg.windMidShrink;bits.push('wind '+Math.round(wind)+' mph');}}
    if(wx&&wx.precip){s+=cfg.precipShrink;bits.push('heavy precipitation');}
    return {shrink:Math.min(cfg.weatherShrinkCap,s),note:bits.join(' + ')};
  }
  function predict(g0,opts){
    opts=opts||{};
    const g=gameById.get(g0.game_id||g0.id);if(!g)return null;
    const R=ratingsAsOf(g.season,g.week);
    const team=t=>({S:R.S[t]||0,OFF:R.OFF[t]||0,DEF:R.DEF[t]||0,TO:R.TO[t]||0});
    const H=team(g.h),A=team(g.a);
    const k=cfg.pointsPerYpp;
    const comp={
      strength:cfg.wScore*(H.S-A.S),
      effHomeOff:cfg.wEff*k*H.OFF,effHomeDef:-cfg.wEff*k*H.DEF,effAwayOff:-cfg.wEff*k*A.OFF,effAwayDef:cfg.wEff*k*A.DEF,
      turnovers:cfg.toCoef*(H.TO-A.TO)
    };
    const ratingDiff=comp.strength+comp.effHomeOff+comp.effHomeDef+comp.effAwayOff+comp.effAwayDef+comp.turnovers;
    const wx=weatherInfo(g,opts.weather);
    const weather=-wx.shrink*ratingDiff;
    const hfa=g.neutral?0:cfg.hfa;
    let rest=restAdj(g.hrest)-restAdj(g.arest);let travel=travelAdj(g);
    const rt=clamp(rest+travel,-cfg.travelCapTotal,cfg.travelCapTotal);
    if(rest+travel!==0){const f=rt/(rest+travel);rest*=f;travel*=f;}
    const ih=injuryPenalty(g.h,g.season,g.week),ia=injuryPenalty(g.a,g.season,g.week);
    const qb=ia.qb-ih.qb,inj=ia.other-ih.other;
    const stakes=stakesAdj(g);
    const spread=ratingDiff+weather+hfa+rest+travel+qb+inj+stakes.adj; // positive = home favored (same sign as nflverse spread_line)
    const vegas=g.line;
    const out={id:g.id,season:g.season,week:g.week,home:g.h,away:g.a,spread,vegas,comp:Object.assign({},comp,{weather,hfa,rest,travel,qb,inj,stakes:stakes.adj}),
      info:{ratingH:H,ratingA:A,rankOff:R.rankOff,rankDef:R.rankDef,rankS:R.rankS,wx,ih,ia,neutral:g.neutral,games:R.games,stakes},edge:null,side:null,tier:'none',pick:null};
    if(vegas!==null&&vegas!==undefined){
      out.edge=spread-vegas;const ae=Math.abs(out.edge);
      out.tier=ae>=cfg.strongMin?'Strong':ae>=cfg.pickMin?'Pick':ae>=cfg.leanMin?'Lean':'none';
      out.side=out.edge>0?'home':'away';
      if(out.tier!=='none')out.pick={team:out.side==='home'?g.h:g.a,line:out.side==='home'?-vegas:vegas};
      if(g.margin!==null){const m=g.margin;out.result=m===vegas?'P':(out.side==='home'?(m>vegas?'W':'L'):(m<vegas?'W':'L'));out.ats=m-vegas;}
    }
    out.reasons=out.tier==='none'?[]:reasons(out);
    return out;
  }
  /* plain-English reasons: the biggest drivers that favor the pick side */
  function reasons(p){
    const home=p.home,away=p.away,I=p.info,c=p.comp;const dir=p.side==='home'?1:-1;const items=[];
    const add=(pts,text)=>{if(pts*dir>=0.4)items.push({pts:Math.abs(pts),text});};
    const fav=(pts,a,b)=>pts>=0?a:b;
    const gap=Math.abs(I.ratingH.S-I.ratingA.S);
    add(c.strength,`${ nick(fav(c.strength,home,away))} rate ${ gap.toFixed(1)} pts better than ${ nick(fav(c.strength,away,home))} on opponent-adjusted scoring margin (${ ord(I.rankS[fav(c.strength,home,away)])} of 32)`);
    add(c.effHomeOff,`${ nick(home)} offense ranks ${ ord(I.rankOff[home])} in yards per play`);
    add(c.effHomeDef,`${ nick(home)} defense ranks ${ ord(I.rankDef[home])} in yards per play allowed`);
    add(c.effAwayOff,`${ nick(away)} offense ranks ${ ord(I.rankOff[away])} in yards per play`);
    add(c.effAwayDef,`${ nick(away)} defense ranks ${ ord(I.rankDef[away])} in yards per play allowed`);
    add(c.turnovers,`${ nick(fav(c.turnovers,home,away))} have the better turnover margin (small weight)`);
    add(c.rest,`${ nick(fav(c.rest,home,away))} have the rest edge`);
    add(c.travel,`${ nick(away)} travel a long way`);
    if(c.qb*dir>=0.4){const out=c.qb>0?away:home;const n=c.qb>0?I.ia.qbNote:I.ih.qbNote;add(c.qb,`${ nick(out)} QB ${ n||'is banged up'}`);}
    if(Math.abs(c.inj)>=0.4){const w=c.inj>0?away:home;const fl=(c.inj>0?I.ia:I.ih).flagged;add(c.inj,`${ nick(w)} have more injuries${ fl.length?' ('+fl.join(', ')+')':''}`);}
    if(c.weather*dir>=0.3&&I.wx.note)add(c.weather,`Bad weather (${ I.wx.note}) shrinks the favorite's edge`);
    if(c.stakes*dir>=0.4&&I.stakes&&I.stakes.note)add(c.stakes,I.stakes.note);
    items.sort((a,b)=>b.pts-a.pts);const top=items.slice(0,3);const total=top.reduce((x,i)=>x+i.pts,0);const out=top.map(i=>i.text);
    if(out.length<2&&total<Math.abs(p.edge)*0.6)out.push("The model's overall rating gap is "+(Math.abs(p.spread)<Math.abs(p.vegas)?'smaller':'bigger')+" than the market's");
    return out;
  }
  function urgencyTier(t){
    if(!t)return null;
    if(t.locked)return 'locked';
    if(t.eliminated)return 'eliminated';
    if(t.urgent)return 'urgent';
    return 'neutral';
  }
  function stakesAdj(g){
    const empty={adj:0,note:'',kind:null,home:null,away:null,active:false};
    if(!playoffs)return empty;
    const snap=playoffs.snapshot(g.season,g.week);
    if(!snap.stakesActive)return empty;
    const H=snap.teams[g.h],A=snap.teams[g.a];
    if(!H||!A)return empty;
    const ht=urgencyTier(H),at=urgencyTier(A);
    let adj=0,kind=null,note='';
    const apply=(urgentTeam,other,weight,kindName)=>{
      adj=urgentTeam.team===g.h?weight:-weight;
      kind=kindName;
      const otherWord=urgencyTier(other)==='locked'?'are locked into their seed':'are eliminated';
      note=`${nick(urgentTeam.team)} are fighting for playoff stakes (${urgentTeam.conf} #${urgentTeam.seed}, ${urgentTeam.label||'alive'}) while ${nick(other.team)} ${otherWord} (${other.conf} #${other.seed})`;
    };
    if(ht==='urgent'&&at==='eliminated')apply(H,A,cfg.stakesElim,'urgent-eliminated');
    else if(at==='urgent'&&ht==='eliminated')apply(A,H,cfg.stakesElim,'urgent-eliminated');
    else if(ht==='urgent'&&at==='locked')apply(H,A,cfg.stakesLocked,'urgent-locked');
    else if(at==='urgent'&&ht==='locked')apply(A,H,cfg.stakesLocked,'urgent-locked');
    return {adj,note,kind,home:H,away:A,active:true,homeTier:ht,awayTier:at};
  }
  function pickText(p){if(!p||!p.pick)return null;return nameOf(p.pick.team)+' '+signed(p.pick.line);}
  function modelLineText(p){const s=p.spread;if(Math.abs(s)<0.25)return 'Pick\'em';const fav=s>0?p.home:p.away;return fav+' -'+Math.abs(s).toFixed(1);}
  return {cfg,predict,ratingsAsOf,injuryReport,injuryPenalty,qbInfo,pickText,modelLineText,allGames,completed,tg,playoffs,stakesAdj};
}

/* ---- scoring a set of predictions: W-L-P overall and by tier ---- */
function summarize(preds){
  const mk=()=>({w:0,l:0,p:0});const out={all:mk(),Lean:mk(),Pick:mk(),Strong:mk()};
  for(const p of preds){if(!p||p.tier==='none'||!p.result)continue;const key=p.result==='W'?'w':p.result==='L'?'l':'p';out.all[key]++;out[p.tier][key]++;}
  for(const k in out){const r=out[k];const dec=r.w+r.l;r.pct=dec?r.w/dec:null;r.n=r.w+r.l+r.p;}
  return out;
}
const api={create,summarize,DEFAULTS,norm,num};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.ScoutModel=api;
})(typeof globalThis!=='undefined'?globalThis:this);
