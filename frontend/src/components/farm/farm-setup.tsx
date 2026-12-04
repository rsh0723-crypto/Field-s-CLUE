"use client";

import { type FormEvent, useState } from "react";
import { useFarms } from "@/components/app/farm-context";
import { useCanCreateFarm, useDemoAccount } from "@/components/demo-access";

/** Current farm summary and, for writers, registering another farm. `formOnly` shows just the form. */
export function FarmSetup({ formOnly = false, onCreated }: { formOnly?: boolean; onCreated?: () => void } = {}) {
  const canCreate = useCanCreateFarm();
  const { role } = useDemoAccount();
  const { farm, farms, addFarm, fixture, fixtureError } = useFarms();
  const ownFarms = farms.filter((item) => item.shared === false && item.editable).length;
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      await addFarm({
        name: String(values.get("name") || ""),
        repeat_cropping: values.get("repeat_cropping") === "on",
        cultivation: values.get("cultivation") === "시설재배" ? "시설재배" : "노지재배",
      });
      form.reset(); setMessage("밭을 등록했어요."); onCreated?.();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  // One plain form (no inner box): beginners only need a name.
  const registerForm = <form onSubmit={submit} className="farm-form"><fieldset disabled={busy}>
    <label>밭 이름<input name="name" required maxLength={80} placeholder="예: 베란다 텃밭, 주말농장" /></label>
    <fieldset className="farm-cultivation"><legend>재배 방식</legend>
      <label className="checkbox"><input type="radio" name="cultivation" value="노지재배" defaultChecked />노지(밭)</label>
      <label className="checkbox"><input type="radio" name="cultivation" value="시설재배" />시설(하우스)</label>
    </fieldset>
    <label className="checkbox"><input type="checkbox" name="repeat_cropping" />작년에도 같은 자리에 같은 작물을 심었어요(이어짓기)</label>
    <button type="submit">밭 등록하기</button>
  </fieldset></form>;

  if (formOnly) return canCreate ? <section className="farm-setup farm-setup-plain" aria-label="밭 등록">
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
    {registerForm}
  </section> : null;

  return <section className="farm-setup" aria-label="밭 정보">
    {farm && <div className="farm-card">
      <div><strong>{farm.name}</strong><p className="hint">{[farm.crop, farm.cultivation === "시설재배" ? "시설" : "노지", farm.planted_on && `${farm.planted_on} 정식`, farm.repeat_cropping && "연작"].filter(Boolean).join(" · ")}</p></div>
      {fixture?.farm_id === farm.id && <span className="chip chip-synthetic">합성 예시</span>}
      {role === "visitor" && <span className="chip chip-synthetic">{farm.editable ? "내 밭" : "공용 · 읽기 전용"}</span>}
    </div>}
    {fixtureError && <p className="hint">{fixtureError}</p>}
    {farm && fixture?.farm_id === farm.id && <p className="hint">공용 예시 밭이에요. 실제 농가 정보 대신 예시 밭과 기록을 보여 줘요.</p>}
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
    {canCreate && <details open={!farms.length || (role === "visitor" && ownFarms === 0)}>
      <summary>{role === "visitor" ? "내 밭 만들기" : "새 밭 등록하기"}</summary>
      {registerForm}
    </details>}
  </section>;
}
