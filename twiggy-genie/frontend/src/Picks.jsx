import React, { useState, useEffect } from "react";
import { Plus } from "lucide-react";

export function Picks({ api, city, revision, restaurant, add, disabled }) {
  const [data, set] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await api(
          "recommendations" +
            (restaurant
              ? "?restaurant_id=" + encodeURIComponent(restaurant)
              : ""),
          undefined,
          "GET",
          controller.signal,
        );
        const next = await response.json();
        if (!controller.signal.aborted) set(next);
      } catch {
        if (!controller.signal.aborted) set({ failed: true });
      }
    }
    set(null);
    load();
    const timer = setInterval(load, 900000);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [city, revision, restaurant]);
  if (!data) return <p className="mt-6">Finding local picks…</p>;
  if (data.failed)
    return (
      <p className="mt-6">
        Local picks are unavailable. You can still order in chat.
      </p>
    );
  return (
    <section
      className="mt-5 space-y-2"
      aria-label="Personalized recommendations"
    >
      <div className="flex items-center flex-wrap gap-2">
        <b>
          {data.meal} in {data.city}
        </b>
        {data.weather ? (
          <a
            className="text-xs underline"
            href="https://open-meteo.com/"
            target="_blank"
            rel="noreferrer"
          >
            {data.weather.condition} · {data.weather.temp}°C · Open-Meteo
          </a>
        ) : (
          <p>Weather unavailable</p>
        )}
      </div>
      {!data.choices.length && (
        <p>No more matches within your budget and dietary preferences.</p>
      )}
      {data.choices.map((d) => (
        <div
          key={d.id}
          className="flex items-center justify-between gap-2 py-3 border-t border-stone-200"
        >
          <div>
            <b>{d.name}</b>
            <p>
              {d.restaurant} · {d.eta_minutes} min · ★ {d.rating}
            </p>
            <p className="!text-[#b94419]">{d.reasons.join(" · ")}</p>
          </div>
          <button
            className="chip shrink-0"
            disabled={disabled || revision !== data.revision}
            aria-label={"Add " + d.name}
            onClick={() => add(d)}
          >
            <Plus size={15} />₹{d.price}
          </button>
        </div>
      ))}
    </section>
  );
}
