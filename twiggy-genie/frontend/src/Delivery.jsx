import React, {useEffect, useRef, useState} from "react";
import {Pencil, House, BriefcaseBusiness, MapPin, Check, Plus, X, ChevronDown} from "lucide-react";

const icons = {Home:House, Work:BriefcaseBusiness, Other:MapPin};

export function Delivery({api, profile, cart, disabled, onChange, triggerRef, onIssue}) {
  const dialog = useRef(null);
  const [entries,setEntries] = useState([]);
  const [cities,setCities] = useState([]);
  const [draft,setDraft] = useState(null);
  const editing = !!draft?.id;
  const street = draft?.area ? draft.address.slice(0,-draft.area.length-2) : draft?.address;
  const [pending,setPending] = useState(false);
  const [error,setError] = useState("");
  const active = entries[0];
  const Icon = icons[active?.label] || House;

  async function refresh() {
    const data = await (await api("addresses")).json();
    setEntries(data);
    onIssue?.(data[0]?.issue || "");
  }
  useEffect(()=>{
    refresh().catch(e=>setError(e.message));
  },[]);
  async function open(){
    setError("");
    setDraft(null);
    dialog.current.showModal();
    try {
      await refresh();
      setCities((await (await api("options")).json()).cities);
    } catch(e) {setError(e.message)}
  }
  async function choose(address) {
    if(address.id && address.id === active?.id) {
      dialog.current.close();
      return;
    }
    const clear = (!editing || draft.id === active?.id) && address.city !== profile.city && cart.items.length > 0;
    if(clear && !window.confirm("Changing cities will clear your cart. Continue?")) return;
    setPending(true);
    setError("");
    try {
      const path = editing ? "addresses/"+draft.id : address.id ? "addresses/"+address.id+"/select" : "addresses";
      const res = await api(path+(clear?"?clear_cart=true":""),address.id?{}:address,editing?"PUT":"POST");
      const data = await res.json();
      setEntries(data.addresses);
      onIssue?.(data.addresses[0]?.issue || "");
      if(editing && draft.id !== data.addresses[0].id) {
        setDraft(null);
        return;
      }
      onChange(data.profile);
      dialog.current.close();
    } catch(e) {setError(e.message)}
    finally {setPending(false)}
  }

  return <>
    <button ref={triggerRef} type="button" className="flex items-center gap-2 min-w-0 text-left rounded-xl py-1 px-2 hover:bg-white" aria-haspopup="dialog"
      aria-label={"Select delivery address, "+(active?.label || "Home")+", "+profile.city}
      disabled={disabled} onClick={open}>
      <Icon className="shrink-0 text-[#c54921]" size={19}/>
      <span className="min-w-0">
        <span className="flex items-center gap-1 font-bold">{active?.label || "Home"} <ChevronDown size={15}/></span>
        <span className="block truncate max-w-64 text-sm text-[#597064]">
          {active?.issue ? "Check delivery address" : [active?.area || profile.address,profile.city].filter(Boolean).join(", ")}
        </span>
      </span>
    </button>
    <dialog ref={dialog} aria-labelledby="delivery-title" className="m-auto w-[min(92vw,440px)] max-h-[90dvh] rounded-3xl p-6 text-inherit backdrop:bg-black/40 backdrop:backdrop-blur-sm">
      <div className="flex justify-between items-center gap-2 mb-5">
        <h2 id="delivery-title">{editing?"Edit address":draft?"Add new address":"Select delivery address"}</h2>
        <button aria-label="Close addresses" disabled={pending} onClick={()=>dialog.current.close()}><X size={21}/></button>
      </div>
      {draft ? <form className="space-y-4" onSubmit={e=>{
        e.preventDefault();
        choose(Object.fromEntries(new FormData(e.currentTarget)));
      }}>
        <fieldset className="flex gap-2 flex-wrap">
          <legend className="mb-2 text-sm">Save as</legend>
          {Object.entries(icons).map(([name,LabelIcon])=>
            <label key={name} className="chip has-checked:bg-[#edf4e9] has-checked:border-[#20523e]">
              <input type="radio" name="label" className="sr-only" value={name} defaultChecked={name===(draft.label || (active?.issue ? "Home" : "Work"))}/>
              <LabelIcon size={16}/>{name}
            </label>)}
        </fieldset>
        <label className="block">Flat, building and street
          <input name="street" defaultValue={street || ""} required maxLength={135} placeholder="Flat 302, 5th Main Road"/>
        </label>
        <label className="block">Area or neighbourhood
          <input name="area" defaultValue={draft.area || ""} required maxLength={60} placeholder="Koramangala"/>
        </label>
        <label className="block">City
          <select name="city" required defaultValue={draft.city || profile.city}>
            {cities.map(city=><option key={city}>{city}</option>)}
          </select>
        </label>
        <p>Delivery times are estimated from the city centre.</p>
        <button className="primary w-full" disabled={pending||!cities.length}>{editing?"Save changes":"Save and deliver here"}</button>
        <button type="button" className="w-full" disabled={pending} onClick={()=>{setError("");setDraft(null)}}>Back to addresses</button>
      </form> : <div className="space-y-2">
        {active?.issue && <p className="text-red-700">{active.issue}</p>}
        {entries.map((entry,index)=>{
          const LabelIcon=icons[entry.label];
          return <div key={entry.id} className={"flex items-center rounded-2xl pr-2 "+(index===0?"bg-[#edf4e9]":"")}>
          <button type="button" disabled={pending || !!entry.issue} aria-pressed={index===0}
            onClick={()=>choose(entry)} className="flex flex-1 min-w-0 items-start text-left gap-3 rounded-2xl p-3 hover:bg-stone-50 aria-pressed:bg-[#edf4e9]">
            <LabelIcon size={20} className="mt-0.5 shrink-0"/>
            <span className="flex-1 min-w-0"><b>{entry.label}</b>
            <span className="block text-sm text-[#597064] break-words">{entry.address}, {entry.city}</span>
            {entry.issue && <span className="text-xs text-red-700">Needs correction</span>}</span>
            {index===0 && !entry.issue && <Check size={20}/>}
          </button>
          <button type="button" aria-label={"Edit "+entry.label+" address"}
            className="flex items-center gap-1 text-sm font-semibold text-[#b94419] rounded-lg p-2 hover:bg-orange-50"
            disabled={pending||!cities.length} onClick={()=>{setError("");setDraft(entry)}}>
            <Pencil size={15}/>Edit
          </button>
          </div>
        })}
        <button className="flex gap-2 items-center font-semibold text-[#b94419] p-4" disabled={pending||!cities.length}
          onClick={()=>{setError("");setDraft({})}}><Plus size={19}/>Add new address</button>
      </div>}
      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
    </dialog>
  </>;
}
