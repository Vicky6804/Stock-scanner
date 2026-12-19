// Plain-language definitions attached as tooltips to metric labels (dt/th) everywhere in the Lab.
const GLOSSARY=[
 [/^sharpe|sharpe ratio/i,'Sharpe ratio: mean period return divided by its standard deviation, annualised. Sensitive to sample length and non-normal returns; not a probability of profit.'],
 [/^deflated sharpe/i,'Deflated Sharpe: probability the true Sharpe exceeds zero after adjusting for the number of trials, skew and kurtosis.'],
 [/^sortino/i,'Sortino ratio: like Sharpe but divides by downside deviation only.'],
 [/^calmar/i,'Calmar ratio: annualised return divided by maximum drawdown magnitude.'],
 [/max(imum)? drawdown|^drawdown/i,'Drawdown: decline of equity from its running peak. Maximum drawdown is the largest such decline in the sample.'],
 [/profit factor/i,'Profit factor: gross profit divided by gross loss, after modeled costs. Unstable with few trades.'],
 [/expectancy|average trade/i,'Expectancy: mean net profit or loss per trade after modeled fees, slippage and spread.'],
 [/win rate|positive fraction|hit rate/i,'Fraction of outcomes above zero. Says nothing about the size of wins versus losses.'],
 [/^cagr|annuali[sz]ed return/i,'Compound annual growth rate implied by the sample; extrapolating short samples is unreliable.'],
 [/turnover/i,'Turnover: traded notional relative to equity over the period; drives cost.'],
 [/exposure|utili[sz]ation/i,'Exposure: position notional as a share of equity at a point in time.'],
 [/rank ic|information coefficient/i,'Rank IC: Spearman correlation between a factor score and the subsequent return across assets.'],
 [/funding/i,'Funding rate: periodic payment between perpetual longs and shorts; positive means longs pay shorts.'],
 [/^basis/i,'Basis: perpetual price minus spot price, here in basis points of spot.'],
 [/open interest|^oi /i,'Open interest: total outstanding perpetual contracts on this venue only; not global positioning.'],
 [/^cvd|cumulative volume delta/i,'Cumulative volume delta: running sum of aggressive buy minus aggressive sell volume.'],
 [/^delta/i,'Volume delta: aggressive buy volume minus aggressive sell volume within the bar.'],
 [/vwap/i,'Volume-weighted average price over the stated window.'],
 [/\batr\b|average true range/i,'Average true range: mean of the true range (gap-inclusive high–low) over the window.'],
 [/z-?score/i,'Z-score: distance from the trailing mean in trailing standard deviations, using only past data.'],
 [/half-?life/i,'Half-life: estimated bars for a spread deviation to halve under a mean-reverting model.'],
 [/hedge ratio/i,'Hedge ratio: units of the second asset per unit of the first, estimated on the training window only.'],
 [/\bpbo\b|probability of backtest overfitting/i,'Probability of backtest overfitting: share of combinatorial splits where the in-sample best is below median out of sample.'],
 [/liquidation/i,'Liquidation price: mark price at which isolated margin falls to maintenance margin under the stated rate; venue tiers may differ.'],
 [/maintenance margin/i,'Maintenance margin: minimum margin to keep a position open; below it the venue liquidates.'],
 [/initial margin/i,'Initial margin: notional divided by leverage, reserved when opening.'],
 [/slippage/i,'Slippage: modeled adverse difference between reference price and fill.'],
 [/spread/i,'Bid–ask spread; half is charged per fill in modeled costs.'],
 [/correlation/i,'Pearson correlation of aligned log returns; unstable in short samples and across regimes.'],
 [/advance \/ decline|advances|declines|unchanged/i,'Count of scoped instruments whose 24h return is above, below or equal to zero; the ratio is advances divided by declines.'],
 [/new 20-bar closing (highs|lows)/i,'Instruments whose latest completed close is the highest (or lowest) of the last 20 completed bars.'],
 [/equal-weight/i,'Simple average across instruments with valid data, each weighted equally regardless of size.'],
 [/24h return/i,'Percentage change from the close 24 hours earlier to the latest completed close.'],
 [/breadth|above ema/i,'Breadth: share of scoped instruments satisfying the condition among those with valid data.'],
];
const tag=el=>{if(el.dataset.glossary)return;const text=el.textContent.trim();if(!text||text.length>80)return;
 for(const [re,def] of GLOSSARY)if(re.test(text)){el.dataset.glossary='1';if(!el.title)el.title=def;el.setAttribute('aria-description',def);el.classList.add('q-term');return;}
 el.dataset.glossary='0';};
const scan=root=>root.querySelectorAll?.('dt,th').forEach(tag);
scan(document);
new MutationObserver(records=>{for(const r of records)for(const n of r.addedNodes)if(n.nodeType===1){if(/^(DT|TH)$/.test(n.tagName))tag(n);scan(n);}})
 .observe(document.body,{childList:true,subtree:true});
