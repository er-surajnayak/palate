'use client';

import { useState } from 'react';
import { ImagePlus, Trash2 } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { API_BASE_URL, ApiError, apiFetch, type RestaurantResponse } from '@/lib/api-client';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const inputClass = 'mt-1.5 min-h-11 w-full min-w-0 rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso outline-none transition placeholder:text-text-muted/70 focus:border-paprika focus:ring-2 focus:ring-paprika/20 disabled:opacity-60';
const cardClass = 'min-w-0 rounded-3xl border border-border bg-surface p-5 sm:p-6';
const labelClass = 'block text-xs font-semibold text-espresso';

function Field({ label, value, onChange, disabled, type = 'text', placeholder, id }: {
  label: string; value: string; onChange: (value: string) => void; disabled: boolean;
  type?: string; placeholder?: string; id: string;
}) {
  return <label htmlFor={id} className={labelClass}>{label}
    <input id={id} type={type} value={value} onChange={(event) => onChange(event.target.value)}
      disabled={disabled} placeholder={placeholder} className={inputClass} />
  </label>;
}

export function RestaurantProfileForm({ restaurant }: { restaurant: RestaurantResponse }) {
  const { canManageSettings, canManageMenus, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const branding = (restaurant.branding_metadata ?? {}) as Record<string, unknown>;
  const opHours = (restaurant.operating_hours ?? {}) as Record<string, unknown>;
  const [name, setName] = useState(restaurant.name ?? '');
  const [description, setDescription] = useState(restaurant.description ?? '');
  const [address, setAddress] = useState(restaurant.address ?? '');
  const [city, setCity] = useState(restaurant.city ?? '');
  const [country, setCountry] = useState(restaurant.country ?? '');
  const [phone, setPhone] = useState(restaurant.phone ?? '');
  const [email, setEmail] = useState(restaurant.email ?? '');
  const [website, setWebsite] = useState(restaurant.website ?? '');
  const [cuisineInput, setCuisineInput] = useState((restaurant.cuisine_types ?? []).join(', '));
  const [primaryColor, setPrimaryColor] = useState(typeof branding.primary_color === 'string' ? branding.primary_color : '#241C18');
  const [accentColor, setAccentColor] = useState(typeof branding.accent_color === 'string' ? branding.accent_color : '#A83F28');
  const [tagline, setTagline] = useState(typeof branding.tagline === 'string' ? branding.tagline : '');
  const [hours, setHours] = useState<Record<string, string>>(() => Object.fromEntries(DAYS.map((day) => [day, typeof opHours[day] === 'string' ? opHours[day] : ''])));
  const [saving, setSaving] = useState(false);
  const [uploadingAsset, setUploadingAsset] = useState<'logo' | 'cover' | null>(null);

  const save = async () => {
    setSaving(true);
    try {
      const cuisine_types = cuisineInput.split(',').map((c) => c.trim()).filter(Boolean);
      const operating_hours: Record<string, string> = {};
      for (const day of DAYS) if (hours[day]?.trim()) operating_hours[day] = hours[day].trim();
      await apiFetch<RestaurantResponse>(`/api/v1/restaurants/${restaurant.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name: name.trim(), description: description.trim() || null,
          address: address.trim() || null, city: city.trim() || null,
          country: country.trim() || null, phone: phone.trim() || null,
          email: email.trim() || null, website: website.trim() || null,
          cuisine_types, operating_hours,
          branding_metadata: { primary_color: primaryColor, accent_color: accentColor, tagline: tagline.trim() || null },
        }),
      });
      await refreshWorkspaces();
      notify('success', 'Restaurant profile saved');
    } catch (error) {
      notify('error', 'Failed to save profile', error instanceof ApiError ? error.message : undefined);
    } finally { setSaving(false); }
  };

  const upload = async (assetType: 'logo' | 'cover', file?: File) => {
    if (!file) return;
    if (!/\.(png|jpe?g|webp)$/i.test(file.name)) {
      notify('error', 'Choose a PNG, JPG, or WebP image');
      return;
    }
    setUploadingAsset(assetType);
    try {
      const formData = new FormData();
      formData.append('file', file);
      await apiFetch<RestaurantResponse>(`/api/v1/restaurants/${restaurant.id}/assets/${assetType}`, {
        method: 'POST', isFormData: true, body: formData,
      });
      await refreshWorkspaces();
      notify('success', `${assetType === 'logo' ? 'Logo' : 'Cover image'} uploaded`);
    } catch (error) {
      notify('error', 'Upload failed', error instanceof ApiError ? error.message : undefined);
    } finally { setUploadingAsset(null); }
  };

  const remove = async (assetType: 'logo' | 'cover') => {
    setUploadingAsset(assetType);
    try {
      await apiFetch<RestaurantResponse>(`/api/v1/restaurants/${restaurant.id}/assets/${assetType}`, { method: 'DELETE' });
      await refreshWorkspaces();
      notify('success', `${assetType === 'logo' ? 'Logo' : 'Cover image'} removed`);
    } catch (error) {
      notify('error', 'Remove failed', error instanceof ApiError ? error.message : undefined);
    } finally { setUploadingAsset(null); }
  };

  const assetCard = (type: 'logo' | 'cover', url?: string | null) => <div className={cardClass}>
    <div className="flex items-center gap-2"><ImagePlus className="h-4 w-4 text-paprika" aria-hidden /><h3 className="font-display text-lg text-espresso">{type === 'logo' ? 'Logo' : 'Cover image'}</h3></div>
    {url ? <div className="mt-4 overflow-hidden rounded-2xl border border-border bg-porcelain">
      {/* Uploaded restaurant media is served by the API and may not have an image optimization host. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`${API_BASE_URL}${url}`} alt={type === 'logo' ? 'Restaurant logo' : 'Restaurant cover'} className={type === 'logo' ? 'h-28 w-28 object-cover' : 'h-36 w-full object-cover'} />
    </div> : <div className="mt-4 flex h-28 items-center justify-center rounded-2xl bg-porcelain text-sm text-text-muted">No {type === 'logo' ? 'logo' : 'cover image'} uploaded</div>}
    {canManageMenus && <div className="mt-4 flex flex-wrap items-center gap-3 rounded-2xl border border-dashed border-border p-3"
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => { event.preventDefault(); if (!uploadingAsset) void upload(type, event.dataTransfer.files[0]); }}>
      <label className="inline-flex min-h-10 cursor-pointer items-center rounded-xl bg-paprika px-4 text-xs font-semibold text-white hover:bg-paprika-dark">
        {uploadingAsset === type ? 'Uploading…' : url ? 'Replace image' : 'Upload image'}
        <input type="file" accept=".png,.jpg,.jpeg,.webp" disabled={Boolean(uploadingAsset)} className="sr-only" aria-label={`Upload ${type}`} onChange={(event) => { void upload(type, event.target.files?.[0]); event.target.value = ''; }} />
      </label>
      {url && <button type="button" disabled={Boolean(uploadingAsset)} onClick={() => void remove(type)} className="inline-flex min-h-10 items-center gap-1 rounded-xl px-3 text-xs font-semibold text-paprika hover:bg-oat disabled:opacity-50"><Trash2 className="h-3.5 w-3.5" aria-hidden />Remove</button>}
      <span className="text-xs text-text-muted">Drag and drop or choose PNG, JPG, or WebP</span>
    </div>}
  </div>;

  return <div className="space-y-5">
    {!canManageSettings && <div role="note" className="rounded-2xl border border-border bg-oat/40 p-4 text-sm text-espresso">Read-only profile. Only restaurant Owners can update core restaurant details.</div>}
    <section className={cardClass}>
      <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-display text-xl font-medium text-espresso">Restaurant details</h2><p className="mt-1 text-xs text-text-muted">City, address or locality, and contact details help guests recognize your restaurant.</p></div>
        {canManageSettings && <button type="button" onClick={() => void save()} disabled={saving} className="min-h-11 rounded-xl bg-paprika px-5 text-sm font-semibold text-white hover:bg-paprika-dark disabled:opacity-50">{saving ? 'Saving…' : 'Save profile'}</button>}
      </div>
      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        <Field id="profile-name" label="Restaurant name" value={name} onChange={setName} disabled={!canManageSettings} />
        <Field id="profile-cuisines" label="Cuisine types (comma-separated)" value={cuisineInput} onChange={setCuisineInput} disabled={!canManageSettings} placeholder="Modern Indian, Café" />
        <label htmlFor="profile-desc" className={`${labelClass} sm:col-span-2`}>Description<textarea id="profile-desc" rows={3} value={description} onChange={(event) => setDescription(event.target.value)} disabled={!canManageSettings} placeholder="Describe your kitchen and atmosphere" className={inputClass} /></label>
        <Field id="profile-address" label="Street address / locality" value={address} onChange={setAddress} disabled={!canManageSettings} />
        <Field id="profile-city" label="City" value={city} onChange={setCity} disabled={!canManageSettings} />
        <Field id="profile-country" label="Country" value={country} onChange={setCountry} disabled={!canManageSettings} />
        <Field id="profile-phone" label="Contact number" value={phone} onChange={setPhone} disabled={!canManageSettings} type="tel" />
        <Field id="profile-email" label="Public contact email" value={email} onChange={setEmail} disabled={!canManageSettings} type="email" />
        <Field id="profile-website" label="Website" value={website} onChange={setWebsite} disabled={!canManageSettings} type="url" placeholder="https://" />
      </div>
    </section>
    <div className="grid gap-5 md:grid-cols-2">{assetCard('logo', restaurant.logo_url)}{assetCard('cover', restaurant.cover_url)}</div>
    <section className={cardClass}>
      <h2 className="font-display text-xl font-medium text-espresso">Branding & operating hours</h2>
      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <Field id="profile-tagline" label="Brand tagline" value={tagline} onChange={setTagline} disabled={!canManageSettings} />
        <div className="grid grid-cols-2 gap-3 sm:col-span-2">
          {([['brand-primary', 'Primary color', primaryColor, setPrimaryColor], ['brand-accent', 'Accent color', accentColor, setAccentColor]] as const).map(([id, label, color, setter]) => <label key={id} htmlFor={id} className={labelClass}>{label}<span className="mt-1.5 flex items-center gap-2"><input id={id} type="color" value={color} onChange={(event) => setter(event.target.value)} disabled={!canManageSettings} className="h-11 w-14 cursor-pointer rounded-lg border border-border bg-porcelain" /><span className="text-xs font-normal text-text-muted">{color}</span></span></label>)}
        </div>
        {DAYS.map((day) => <Field key={day} id={`hours-${day}`} label={day} value={hours[day] ?? ''} onChange={(value) => setHours((previous) => ({ ...previous, [day]: value }))} disabled={!canManageSettings} placeholder="11:00 - 23:00" />)}
      </div>
    </section>
  </div>;
}
