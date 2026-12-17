/* eslint-disable @next/next/no-img-element */
'use client';

import React, { useState } from 'react';
import {
  Button,
  FileUploaderDropContainer,
  InlineNotification,
  Stack,
  Tag,
  TextArea,
  TextInput,
  Tile,
} from '@carbon/react';
import { Save, TrashCan } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { API_BASE_URL, ApiError, apiFetch, type RestaurantResponse } from '@/lib/api-client';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

function RestaurantProfileForm({
  activeRestaurant,
  canManageSettings,
  canManageMenus,
  refreshWorkspaces,
}: {
  activeRestaurant: RestaurantResponse;
  canManageSettings: boolean;
  canManageMenus: boolean;
  refreshWorkspaces: () => Promise<void>;
}) {
  const { notify } = useToast();
  const branding = (activeRestaurant.branding_metadata ?? {}) as Record<string, unknown>;
  const opHours = (activeRestaurant.operating_hours ?? {}) as Record<string, unknown>;

  const [name, setName] = useState(activeRestaurant.name ?? '');
  const [description, setDescription] = useState(activeRestaurant.description ?? '');
  const [address, setAddress] = useState(activeRestaurant.address ?? '');
  const [city, setCity] = useState(activeRestaurant.city ?? '');
  const [country, setCountry] = useState(activeRestaurant.country ?? '');
  const [phone, setPhone] = useState(activeRestaurant.phone ?? '');
  const [email, setEmail] = useState(activeRestaurant.email ?? '');
  const [website, setWebsite] = useState(activeRestaurant.website ?? '');
  const [cuisineInput, setCuisineInput] = useState((activeRestaurant.cuisine_types ?? []).join(', '));
  const [primaryColor, setPrimaryColor] = useState(
    typeof branding.primary_color === 'string' ? branding.primary_color : '#161616'
  );
  const [accentColor, setAccentColor] = useState(
    typeof branding.accent_color === 'string' ? branding.accent_color : '#0F62FE'
  );
  const [tagline, setTagline] = useState(typeof branding.tagline === 'string' ? branding.tagline : '');
  const [hours, setHours] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    for (const d of DAYS) {
      const val = opHours[d];
      initial[d] = typeof val === 'string' ? val : '';
    }
    return initial;
  });
  const [saving, setSaving] = useState(false);
  const [uploadingAsset, setUploadingAsset] = useState<'logo' | 'cover' | null>(null);

  const handleSaveProfile = async () => {
    setSaving(true);
    try {
      const cuisines = cuisineInput
        .split(',')
        .map((c) => c.trim())
        .filter(Boolean);
      const cleanHours: Record<string, string> = {};
      for (const d of DAYS) {
        if (hours[d]?.trim()) cleanHours[d] = hours[d].trim();
      }
      await apiFetch<RestaurantResponse>(`/api/v1/restaurants/${activeRestaurant.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim() || null,
          address: address.trim() || null,
          city: city.trim() || null,
          country: country.trim() || null,
          phone: phone.trim() || null,
          email: email.trim() || null,
          website: website.trim() || null,
          cuisine_types: cuisines,
          operating_hours: cleanHours,
          branding_metadata: {
            primary_color: primaryColor,
            accent_color: accentColor,
            tagline: tagline.trim() || null,
          },
        }),
      });
      await refreshWorkspaces();
      notify('success', 'Restaurant profile saved');
    } catch (err) {
      notify('error', 'Failed to save profile', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSaving(false);
    }
  };

  const handleAssetUpload = async (assetType: 'logo' | 'cover', files: File[]) => {
    const file = files[0];
    if (!file) return;
    setUploadingAsset(assetType);
    try {
      const formData = new FormData();
      formData.append('file', file);
      await apiFetch<RestaurantResponse>(
        `/api/v1/restaurants/${activeRestaurant.id}/assets/${assetType}`,
        {
          method: 'POST',
          isFormData: true,
          body: formData,
        }
      );
      await refreshWorkspaces();
      notify('success', `${assetType === 'logo' ? 'Logo' : 'Cover image'} uploaded`);
    } catch (err) {
      notify('error', 'Upload failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setUploadingAsset(null);
    }
  };

  const handleAssetDelete = async (assetType: 'logo' | 'cover') => {
    setUploadingAsset(assetType);
    try {
      await apiFetch<RestaurantResponse>(
        `/api/v1/restaurants/${activeRestaurant.id}/assets/${assetType}`,
        { method: 'DELETE' }
      );
      await refreshWorkspaces();
      notify('success', `${assetType === 'logo' ? 'Logo' : 'Cover image'} removed`);
    } catch (err) {
      notify('error', 'Remove failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setUploadingAsset(null);
    }
  };

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Restaurant Profile</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Manage branding, contact information, location, cuisine tags, and operating hours for {activeRestaurant.name}.
          </p>
        </div>
        {canManageSettings && (
          <Button renderIcon={Save} disabled={saving} onClick={handleSaveProfile}>
            {saving ? 'Saving…' : 'Save Profile'}
          </Button>
        )}
      </div>

      {!canManageSettings && (
        <div style={{ marginBottom: '1rem' }}>
          <InlineNotification
            kind="warning"
            lowContrast
            hideCloseButton
            title="Read-Only Profile"
            subtitle="Only restaurant Owners can update core restaurant profile fields."
          />
        </div>
      )}

      <div className="palate-two-col">
        <Tile style={{ padding: '1.5rem' }}>
          <Stack gap={4}>
            <h2 className="cds--type-productive-heading-02">Identity &amp; Description</h2>
            <TextInput
              id="profile-name"
              labelText="Restaurant Name"
              value={name}
              disabled={!canManageSettings}
              onChange={(e) => setName(e.target.value)}
            />
            <TextArea
              id="profile-desc"
              labelText="Description"
              placeholder="Describe your kitchen, atmosphere, and signature dishes…"
              rows={3}
              value={description}
              disabled={!canManageSettings}
              onChange={(e) => setDescription(e.target.value)}
            />
            <TextInput
              id="profile-cuisines"
              labelText="Cuisine Types (comma-separated)"
              placeholder="e.g. Modern Indian, Wood-Fired, Artisanal Coffee"
              value={cuisineInput}
              disabled={!canManageSettings}
              onChange={(e) => setCuisineInput(e.target.value)}
            />
            {cuisineInput.trim() && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                {cuisineInput
                  .split(',')
                  .map((c) => c.trim())
                  .filter(Boolean)
                  .map((c) => (
                    <Tag key={c} size="sm" type="cool-gray">
                      {c}
                    </Tag>
                  ))}
              </div>
            )}

            <h2 className="cds--type-productive-heading-02" style={{ marginTop: '0.5rem' }}>
              Location &amp; Contact
            </h2>
            <TextInput
              id="profile-address"
              labelText="Street Address"
              value={address}
              disabled={!canManageSettings}
              onChange={(e) => setAddress(e.target.value)}
            />
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
              <TextInput
                id="profile-city"
                labelText="City"
                value={city}
                disabled={!canManageSettings}
                onChange={(e) => setCity(e.target.value)}
              />
              <TextInput
                id="profile-country"
                labelText="Country"
                value={country}
                disabled={!canManageSettings}
                onChange={(e) => setCountry(e.target.value)}
              />
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
              <TextInput
                id="profile-phone"
                labelText="Phone"
                value={phone}
                disabled={!canManageSettings}
                onChange={(e) => setPhone(e.target.value)}
              />
              <TextInput
                id="profile-email"
                labelText="Public Contact Email"
                value={email}
                disabled={!canManageSettings}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <TextInput
              id="profile-website"
              labelText="Website"
              placeholder="https://…"
              value={website}
              disabled={!canManageSettings}
              onChange={(e) => setWebsite(e.target.value)}
            />
          </Stack>
        </Tile>

        <Stack gap={4}>
          <Tile style={{ padding: '1.5rem' }}>
            <Stack gap={4}>
              <h2 className="cds--type-productive-heading-02">Logo &amp; Cover Media</h2>
              <div>
                <p className="cds--type-label-01" style={{ marginBottom: '0.5rem' }}>
                  Restaurant Logo (PNG, JPG, WebP)
                </p>
                {activeRestaurant.logo_url && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', marginBottom: '0.75rem' }}>
                    <img
                      src={`${API_BASE_URL}${activeRestaurant.logo_url}`}
                      alt="Restaurant logo"
                      style={{
                        width: '4.5rem',
                        height: '4.5rem',
                        borderRadius: '8px',
                        objectFit: 'cover',
                        border: '1px solid var(--cds-border-subtle)',
                      }}
                    />
                    {canManageMenus && (
                      <Button
                        size="sm"
                        kind="danger--tertiary"
                        renderIcon={TrashCan}
                        disabled={uploadingAsset === 'logo'}
                        onClick={() => handleAssetDelete('logo')}
                      >
                        Remove Logo
                      </Button>
                    )}
                  </div>
                )}
                {canManageMenus && (
                  <FileUploaderDropContainer
                    accept={['.png', '.jpg', '.jpeg', '.webp']}
                    labelText={uploadingAsset === 'logo' ? 'Uploading logo…' : 'Drag & drop or click to upload logo'}
                    onAddFiles={(_, { addedFiles }) => handleAssetUpload('logo', addedFiles)}
                  />
                )}
              </div>

              <div>
                <p className="cds--type-label-01" style={{ marginBottom: '0.5rem' }}>
                  Cover Image (PNG, JPG, WebP)
                </p>
                {activeRestaurant.cover_url && (
                  <div style={{ marginBottom: '0.75rem' }}>
                    <img
                      src={`${API_BASE_URL}${activeRestaurant.cover_url}`}
                      alt="Restaurant cover"
                      style={{
                        width: '100%',
                        height: '8rem',
                        borderRadius: '8px',
                        objectFit: 'cover',
                        border: '1px solid var(--cds-border-subtle)',
                        marginBottom: '0.5rem',
                      }}
                    />
                    {canManageMenus && (
                      <Button
                        size="sm"
                        kind="danger--tertiary"
                        renderIcon={TrashCan}
                        disabled={uploadingAsset === 'cover'}
                        onClick={() => handleAssetDelete('cover')}
                      >
                        Remove Cover
                      </Button>
                    )}
                  </div>
                )}
                {canManageMenus && (
                  <FileUploaderDropContainer
                    accept={['.png', '.jpg', '.jpeg', '.webp']}
                    labelText={uploadingAsset === 'cover' ? 'Uploading cover…' : 'Drag & drop or click to upload cover'}
                    onAddFiles={(_, { addedFiles }) => handleAssetUpload('cover', addedFiles)}
                  />
                )}
              </div>
            </Stack>
          </Tile>

          <Tile style={{ padding: '1.5rem' }}>
            <Stack gap={4}>
              <h2 className="cds--type-productive-heading-02">Branding &amp; Operating Hours</h2>
              <TextInput
                id="profile-tagline"
                labelText="Brand Tagline"
                placeholder="e.g. Seasonal plates & wood-fired sourdough"
                value={tagline}
                disabled={!canManageSettings}
                onChange={(e) => setTagline(e.target.value)}
              />
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
                <div>
                  <label className="cds--label" htmlFor="brand-primary">
                    Primary Color
                  </label>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <input
                      id="brand-primary"
                      type="color"
                      value={primaryColor}
                      disabled={!canManageSettings}
                      onChange={(e) => setPrimaryColor(e.target.value)}
                    />
                    <span className="cds--type-code-01">{primaryColor}</span>
                  </div>
                </div>
                <div>
                  <label className="cds--label" htmlFor="brand-accent">
                    Accent Color
                  </label>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <input
                      id="brand-accent"
                      type="color"
                      value={accentColor}
                      disabled={!canManageSettings}
                      onChange={(e) => setAccentColor(e.target.value)}
                    />
                    <span className="cds--type-code-01">{accentColor}</span>
                  </div>
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem' }}>
                {DAYS.map((day) => (
                  <TextInput
                    key={day}
                    id={`hours-${day}`}
                    size="sm"
                    labelText={day}
                    placeholder="11:00 - 23:00"
                    value={hours[day] ?? ''}
                    disabled={!canManageSettings}
                    onChange={(e) => setHours((prev) => ({ ...prev, [day]: e.target.value }))}
                  />
                ))}
              </div>
            </Stack>
          </Tile>
        </Stack>
      </div>
    </div>
  );
}

export default function RestaurantProfilePage() {
  const { activeRestaurant, canManageSettings, canManageMenus, refreshWorkspaces } = useAuth();
  if (!activeRestaurant) {
    return (
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title="No Restaurant Selected"
        subtitle="Select or create a restaurant first."
      />
    );
  }
  return (
    <RestaurantProfileForm
      key={activeRestaurant.id}
      activeRestaurant={activeRestaurant}
      canManageSettings={canManageSettings}
      canManageMenus={canManageMenus}
      refreshWorkspaces={refreshWorkspaces}
    />
  );
}
