// Look of the Team calendar: a month grid tinted by how many people are away, beside a details panel. Scoped under .tc-*.
export const TEAM_CALENDAR_CSS = `
.tc{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(280px,1fr);grid-template-rows:auto 1fr;grid-template-areas:"main side" "list side";min-height:560px;background:var(--surface,#fff)}
@media(max-width:860px){.tc{grid-template-columns:minmax(0,1fr);grid-template-rows:none;grid-template-areas:"main" "side" "list"}}
.tc-main{grid-area:main;padding:22px 24px 0;min-width:0}
.tc-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:18px}
.tc-title{font-size:26px;line-height:1.1;font-weight:800;letter-spacing:-.02em;color:var(--on-bg)}
.tc-title em{font-style:normal;color:var(--primary);margin-left:8px;font-weight:700}
.tc-nav{display:flex;align-items:center;gap:6px}
.tc-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-width:36px;height:36px;padding:0 12px;border:1px solid var(--outline-v);border-radius:11px;background:var(--surface,#fff);color:var(--on-variant);font:inherit;font-size:12.5px;font-weight:700;cursor:pointer;transition:all .15s ease}
.tc-btn:hover{border-color:var(--primary);color:var(--primary);box-shadow:0 4px 14px color-mix(in srgb,var(--primary) 16%,transparent)}
.tc-btn:focus-visible,.tc-day:focus-visible,.tc-type:focus-visible,.tc-person.is-click:focus-visible{outline:2px solid var(--primary);outline-offset:2px}
.tc-btn.is-brand{background:var(--primary);border-color:var(--primary);color:var(--on-primary,#fff)}
.tc-btn.is-brand:hover{color:var(--on-primary,#fff);filter:brightness(1.06)}
.tc-dow,.tc-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px}
.tc-dow{margin-bottom:6px}
.tc-dow span{padding:4px 0;text-align:center;font-size:10.5px;font-weight:800;letter-spacing:.09em;color:var(--on-variant)}
.tc-dow span:first-child,.tc-dow span:last-child{opacity:.6}
.tc-grid.is-swap{animation:tc-in .28s ease both}
@keyframes tc-in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.tc-day{position:relative;display:flex;flex-direction:column;justify-content:space-between;gap:4px;min-height:78px;padding:8px 9px 8px;border:1px solid transparent;border-radius:14px;background:color-mix(in srgb,var(--on-variant) 4%,var(--surface,#fff));font:inherit;color:inherit;text-align:left;cursor:pointer;transition:transform .14s ease,box-shadow .14s ease,border-color .14s ease,background .14s ease}
.tc-day:hover{transform:translateY(-2px);box-shadow:0 10px 24px color-mix(in srgb,var(--primary) 15%,transparent);border-color:color-mix(in srgb,var(--primary) 40%,transparent)}
.tc-day.is-blank{background:transparent;border:none;box-shadow:none;cursor:default;pointer-events:none}
.tc-day.is-weekend{background:color-mix(in srgb,var(--on-variant) 7%,var(--surface,#fff))}
.tc-day.is-weekend .tc-num{opacity:.6}
.tc-day.is-past .tc-num{opacity:.5}
.tc-day.heat-1{background:color-mix(in srgb,var(--primary) 9%,var(--surface,#fff))}
.tc-day.heat-2{background:color-mix(in srgb,var(--primary) 18%,var(--surface,#fff))}
.tc-day.heat-3{background:color-mix(in srgb,var(--primary) 30%,var(--surface,#fff))}
.tc-day.is-selected{border-color:var(--primary);box-shadow:0 0 0 3px color-mix(in srgb,var(--primary) 24%,transparent),0 12px 26px color-mix(in srgb,var(--primary) 20%,transparent);transform:translateY(-2px)}
.tc-top{display:flex;align-items:center;justify-content:space-between;gap:4px}
.tc-num{display:inline-flex;align-items:center;justify-content:center;min-width:26px;height:26px;padding:0 4px;border-radius:50%;font-size:13px;font-weight:700;color:var(--on-bg)}
.tc-day.is-today .tc-num{background:linear-gradient(135deg,var(--primary),color-mix(in srgb,var(--primary) 55%,#ec4899));color:#fff;font-weight:800;box-shadow:0 4px 12px color-mix(in srgb,var(--primary) 40%,transparent)}
.tc-count{font-size:10.5px;font-weight:800;line-height:1;padding:3px 7px;border-radius:99px;color:var(--primary);background:color-mix(in srgb,var(--primary) 14%,var(--surface,#fff))}
.tc-marks{display:flex;gap:4px;font-size:13px;line-height:1}
.tc-extras{display:flex;flex-direction:column;gap:8px;margin-top:10px}
.tc-ava i{font-size:16px}
.tc-stack{display:flex;align-items:center;min-height:22px}
.tc-face{flex:none;display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;margin-left:-6px;border-radius:50%;border:2px solid var(--surface,#fff);font-size:8.5px;font-weight:800;color:var(--surface,#fff);background:var(--tc-accent,var(--primary))}
.tc-face:first-child{margin-left:0}
.tc-face.is-more{background:var(--on-variant);font-size:8.5px}
@media(max-width:640px){.tc-main{padding:16px 12px 0}.tc-month{margin:16px 12px 18px}.tc-day{min-height:54px;padding:5px}.tc-face{width:16px;height:16px;font-size:0;margin-left:-4px}.tc-count{display:none}.tc-title{font-size:20px}}
.tc-skel{min-height:78px;border-radius:14px;background:linear-gradient(90deg,color-mix(in srgb,var(--on-variant) 6%,transparent),color-mix(in srgb,var(--on-variant) 13%,transparent),color-mix(in srgb,var(--on-variant) 6%,transparent));background-size:200% 100%;animation:tc-shimmer 1.3s linear infinite}
@keyframes tc-shimmer{from{background-position:200% 0}to{background-position:-200% 0}}
.tc-legend{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:16px}
.tc-side{grid-area:side;display:flex;flex-direction:column;gap:16px;padding:22px 20px;border-left:1px solid var(--outline-v);background:linear-gradient(180deg,color-mix(in srgb,var(--primary) 5%,var(--surface,#fff)),var(--surface,#fff) 55%);min-width:0}
@media(max-width:860px){.tc-side{border-left:none;border-top:1px solid var(--outline-v)}}
.tc-kpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.tc-kpi{position:relative;overflow:hidden;padding:12px 14px;border:1px solid var(--outline-v);border-radius:14px;background:var(--surface,#fff)}
.tc-kpi::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--tc-accent,var(--primary))}
.tc-kpi small{display:block;font-size:10px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--on-variant)}
.tc-kpi b{display:block;margin-top:4px;font-size:26px;line-height:1;font-weight:800;color:var(--on-bg)}
.tc-kpi.is-wide{grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:10px;cursor:pointer;font:inherit;text-align:left;color:inherit}
.tc-kpi.is-wide:hover{border-color:var(--primary)}
.tc-kpi.is-wide b{font-size:16px;margin-top:3px}
.tc-kpi i.ti{font-size:20px;color:var(--tc-accent,var(--primary))}
.tc-types{display:flex;flex-wrap:wrap;gap:6px}
.tc-type{display:inline-flex;align-items:center;gap:6px;padding:5px 11px 5px 9px;border:1px solid var(--outline-v);border-radius:99px;background:var(--surface,#fff);font:inherit;font-size:11.5px;font-weight:700;color:var(--on-bg);cursor:pointer;transition:all .14s ease}
.tc-type i{width:9px;height:9px;border-radius:50%;background:var(--tc-accent,var(--primary))}
.tc-type:hover{border-color:var(--tc-accent,var(--primary))}
.tc-type.is-off{opacity:.45;text-decoration:line-through}
.tc-sec{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:11px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--on-variant)}
.tc-dayhead{display:flex;align-items:center;gap:12px}
.tc-datebox{flex:none;display:flex;flex-direction:column;align-items:center;justify-content:center;width:54px;height:58px;border-radius:14px;color:#fff;background:linear-gradient(135deg,var(--primary),color-mix(in srgb,var(--primary) 55%,#ec4899));box-shadow:0 8px 18px color-mix(in srgb,var(--primary) 32%,transparent)}
.tc-datebox small{font-size:9.5px;font-weight:800;letter-spacing:.09em;text-transform:uppercase;opacity:.9}
.tc-datebox b{font-size:21px;line-height:1.1;font-weight:800}
.tc-dayhead h4{margin:0;font-size:15px;font-weight:800;color:var(--on-bg)}
.tc-dayhead p{margin:2px 0 0;font-size:12px;color:var(--on-variant)}
.tc-people{display:flex;flex-direction:column;gap:8px;max-height:340px;overflow:auto;padding:2px}
.tc-person{display:flex;align-items:center;gap:11px;padding:9px 11px;border:1px solid var(--outline-v);border-radius:13px;background:var(--surface,#fff);width:100%;font:inherit;text-align:left;color:inherit}
.tc-person.is-click{cursor:pointer;transition:border-color .14s ease,transform .14s ease}
.tc-person.is-click:hover{border-color:var(--tc-accent,var(--primary));transform:translateX(2px)}
.tc-ava{flex:none;display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:50%;font-size:11.5px;font-weight:800;color:var(--surface,#fff);background:var(--tc-accent,var(--primary));box-shadow:0 0 0 3px color-mix(in srgb,var(--tc-accent,var(--primary)) 22%,transparent)}
.tc-pmain{display:block;flex:1;min-width:0}
.tc-pname{display:block;font-size:13px;font-weight:700;color:var(--on-bg);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tc-pmeta{display:block;margin-top:2px;font-size:11.5px;color:var(--on-variant)}
.tc-pdays{flex:none;font-size:11px;font-weight:800;padding:3px 9px;border-radius:99px;color:var(--tc-accent,var(--primary));background:color-mix(in srgb,var(--tc-accent,var(--primary)) 13%,transparent)}
.tc-month{grid-area:list;min-width:0;margin:20px 24px 22px;padding-top:16px;border-top:1px solid var(--outline-v)}
.tc-people.is-cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));max-height:224px}
@media(max-width:640px){.tc-people.is-cols{grid-template-columns:minmax(0,1fr)}}
.tc-empty{display:flex;flex-direction:column;align-items:center;gap:6px;padding:22px 12px;border:1px dashed var(--outline-v);border-radius:14px;text-align:center;font-size:12.5px;color:var(--on-variant)}
.tc-empty i{font-size:28px;opacity:.5}
`;

export function TeamCalendarStyles() {
  return <style>{TEAM_CALENDAR_CSS}</style>;
}
