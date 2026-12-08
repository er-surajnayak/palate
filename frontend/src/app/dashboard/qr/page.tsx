'use client';

import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Button, InlineNotification, Stack, TextInput, Tile } from '@carbon/react';
import { Copy, Download } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';

export default function QrCodePage() {
  const { activeRestaurant } = useAuth();
  const { notify } = useToast();
  const [pngDataUrl, setPngDataUrl] = useState<string>('');
  const [svgMarkup, setSvgMarkup] = useState<string>('');

  const configuredBase =
    process.env.NEXT_PUBLIC_PUBLIC_MENU_BASE_URL ||
    (typeof window !== 'undefined' ? `${window.location.origin}/m` : 'http://localhost:3000/m');

  const publicUrl = activeRestaurant ? `${configuredBase}/${activeRestaurant.slug}` : '';
  const isLocalhost = publicUrl.includes('localhost') || publicUrl.includes('127.0.0.1');

  useEffect(() => {
    if (!publicUrl) return;
    QRCode.toDataURL(publicUrl, { width: 320, margin: 2 }).then(setPngDataUrl).catch(() => {});
    QRCode.toString(publicUrl, { type: 'svg', width: 320, margin: 2 }).then(setSvgMarkup).catch(() => {});
  }, [publicUrl]);

  const downloadFile = (href: string, filename: string) => {
    const a = document.createElement('a');
    a.href = href;
    a.download = filename;
    a.click();
  };

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">QR Code Management</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Your QR code uses your stable restaurant slug and never changes when menu prices or items are updated.
          </p>
        </div>
      </div>

      {!activeRestaurant ? (
        <InlineNotification
          kind="info"
          lowContrast
          hideCloseButton
          title="No Restaurant Selected"
          subtitle="Create or select a restaurant first."
        />
      ) : (
        <div className="palate-two-col">
          <Tile style={{ padding: '2rem', display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
            {pngDataUrl && (
              <img
                src={pngDataUrl}
                alt={`QR code for ${activeRestaurant.name}`}
                style={{ width: '16rem', height: '16rem', background: '#fff', padding: '0.5rem' }}
              />
            )}
            <p className="cds--type-label-01" style={{ marginTop: '1rem' }}>
              {activeRestaurant.name}
            </p>
          </Tile>

          <Tile style={{ padding: '1.5rem' }}>
            <Stack gap={4}>
              {isLocalhost && (
                <InlineNotification
                  kind="warning"
                  lowContrast
                  hideCloseButton
                  title="Development URL"
                  subtitle="This QR code points to localhost for local development. Set NEXT_PUBLIC_PUBLIC_MENU_BASE_URL for production."
                />
              )}

              <TextInput
                id="public-menu-url"
                labelText="Stable Public Menu URL"
                value={publicUrl}
                readOnly
              />

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem' }}>
                <Button
                  kind="secondary"
                  renderIcon={Copy}
                  onClick={() => {
                    navigator.clipboard?.writeText(publicUrl);
                    notify('success', 'Public link copied');
                  }}
                >
                  Copy Link
                </Button>
                <Button
                  renderIcon={Download}
                  disabled={!pngDataUrl}
                  onClick={() => downloadFile(pngDataUrl, `${activeRestaurant.slug}-qr.png`)}
                >
                  Download PNG
                </Button>
                <Button
                  kind="tertiary"
                  renderIcon={Download}
                  disabled={!svgMarkup}
                  onClick={() => {
                    const blob = new Blob([svgMarkup], { type: 'image/svg+xml' });
                    downloadFile(URL.createObjectURL(blob), `${activeRestaurant.slug}-qr.svg`);
                  }}
                >
                  Download SVG
                </Button>
              </div>
            </Stack>
          </Tile>
        </div>
      )}
    </div>
  );
}
