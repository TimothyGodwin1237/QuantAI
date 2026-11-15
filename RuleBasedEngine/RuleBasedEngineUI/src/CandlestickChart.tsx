import {useEffect,useRef,useState} from 'react';
import {ColorType,createChart,IChartApi,ISeriesApi,SeriesMarker,Time,UTCTimestamp} from 'lightweight-charts';
import {Candle,price,time} from './types';

interface Props {candles:Candle[];selectedTimestamp?:string;fitAll?:boolean;markers?:{timestamp:string;side:string}[];onSelect?:(timestamp:string)=>void;onFollow?:()=>void;title?:string}
const EMPTY_MARKERS:{timestamp:string;side:string}[]=[];
const seconds=(at:string)=>Math.floor(Date.parse(at)/1000) as UTCTimestamp;
export function CandlestickChart({candles,selectedTimestamp,fitAll=false,markers=EMPTY_MARKERS,onSelect,onFollow,title='NIFTY · 1-minute candles'}:Props){
 const container=useRef<HTMLDivElement>(null),chart=useRef<IChartApi|null>(null),series=useRef<ISeriesApi<'Candlestick'>|null>(null),volume=useRef<ISeriesApi<'Histogram'>|null>(null);
 const callbacks=useRef({onSelect});callbacks.current={onSelect};const data=useRef(new Map<number,Candle>());const last=useRef(0);const [hover,setHover]=useState<Candle|null>(null);
 useEffect(()=>{
  const host=container.current;if(!host)return;
  const c=createChart(host,{width:host.clientWidth,height:host.clientHeight||370,layout:{background:{type:ColorType.Solid,color:'#080d16'},textColor:'#94a3b8',fontSize:11},
   grid:{vertLines:{color:'#1b293a'},horzLines:{color:'#1b293a'}},timeScale:{timeVisible:true,secondsVisible:false,rightOffset:8,minBarSpacing:2},
   localization:{timeFormatter:(t:Time)=>typeof t==='number'?time(new Date(t*1000).toISOString()):String(t)},crosshair:{vertLine:{color:'#2dd4bf',labelBackgroundColor:'#0e7490'},horzLine:{color:'#2dd4bf',labelBackgroundColor:'#0e7490'}}});
  const s=c.addCandlestickSeries({upColor:'#10b981',downColor:'#f43f5e',borderVisible:false,wickUpColor:'#10b981',wickDownColor:'#f43f5e',priceFormat:{type:'price',precision:2,minMove:.05}});
  const v=c.addHistogramSeries({priceFormat:{type:'volume'},priceScaleId:'volume'});c.priceScale('volume').applyOptions({scaleMargins:{top:.82,bottom:0}});c.priceScale('right').applyOptions({scaleMargins:{top:.08,bottom:.22}});
  c.subscribeCrosshairMove(p=>setHover(typeof p.time==='number'?data.current.get(p.time)||null:null));
  c.subscribeClick(p=>{if(typeof p.time==='number')callbacks.current.onSelect?.(new Date(p.time*1000).toISOString())});
  chart.current=c;series.current=s;volume.current=v;last.current=0;
  const observer=new ResizeObserver(()=>c.applyOptions({width:host.clientWidth,height:host.clientHeight||370}));observer.observe(host);
  return()=>{observer.disconnect();c.remove();chart.current=null;series.current=null;volume.current=null;last.current=0};
 },[]);
 useEffect(()=>{
  if(!series.current||!volume.current)return;
  const unique=new Map<number,Candle>();for(const r of candles){const t=seconds(r.timestamp);if(Number.isFinite(t)&&[r.open,r.high,r.low,r.close].every(Number.isFinite))unique.set(t,r)}
  const rows=[...unique].sort((a,b)=>a[0]-b[0]);const previous=data.current;data.current=unique;
  const append=last.current>0&&unique.has(last.current)&&rows.length>=previous.size&&rows[0]?.[0]===[...previous.keys()][0];
  const cdata=rows.map(([t,r])=>({time:t as UTCTimestamp,open:r.open,high:r.high,low:r.low,close:r.close}));
  const vdata=rows.map(([t,r])=>({time:t as UTCTimestamp,value:r.volume||0,color:r.close>=r.open?'#10b98155':'#f43f5e55'}));
  if(append){for(let i=0;i<rows.length;i++)if(rows[i][0]>=last.current){series.current.update(cdata[i]);volume.current.update(vdata[i])}}
  else{series.current.setData(cdata);volume.current.setData(vdata)}
  last.current=rows.at(-1)?.[0]||0;
  if(!selectedTimestamp&&rows.length){if(!append)chart.current?.timeScale().setVisibleLogicalRange({from:Math.max(0,rows.length-120),to:rows.length+5});else chart.current?.timeScale().scrollToRealTime()}
 },[candles,selectedTimestamp]);
 useEffect(()=>{
  const all:SeriesMarker<Time>[]=markers.filter(m=>data.current.has(seconds(m.timestamp))).map(m=>({time:seconds(m.timestamp),position:m.side==='CALL'?'belowBar':'aboveBar',color:m.side==='CALL'?'#10e0ac':'#fb527c',shape:m.side==='CALL'?'arrowUp':'arrowDown',text:m.side}));
  const target=selectedTimestamp?seconds(selectedTimestamp):null;
  if(target&&data.current.has(target))all.push({time:target,position:'aboveBar',color:'#22d3ee',shape:'circle',text:'SELECTED'});
  series.current?.setMarkers(all.sort((a,b)=>Number(a.time)-Number(b.time)));
  if(fitAll){chart.current?.timeScale().fitContent();return}
  if(target&&data.current.has(target)){
   const ordered=[...data.current.keys()].sort((a,b)=>a-b);const index=ordered.indexOf(target);
   chart.current?.timeScale().setVisibleLogicalRange({from:Math.max(0,index-35),to:Math.min(ordered.length+5,index+35)});
   const r=data.current.get(target)!;if(series.current)chart.current?.setCrosshairPosition(r.close,target,series.current);
  }
 },[candles,markers,selectedTimestamp,fitAll]);
 return <div className="candle-widget"><div className="candle-heading"><h3>{title} <small>UTC axis · IST details</small></h3>{onFollow&&<button onClick={onFollow}>Follow latest</button>}</div><div className="ohlc-bar">{hover?<><span>{time(hover.timestamp)}</span><span>O {price(hover.open)}</span><span>H {price(hover.high)}</span><span>L {price(hover.low)}</span><b className={hover.close>=hover.open?'correct':'incorrect'}>C {price(hover.close)}</b><span>V {price(hover.volume)}</span></>:<span>Hover to inspect OHLC · drag to pan · scroll to zoom</span>}</div><div className="candle-canvas" ref={container}/>{!candles.length&&<p className="chart-empty">Waiting for completed candles.</p>}</div>;
}
