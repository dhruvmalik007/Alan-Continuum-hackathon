import { readFileSync, writeFileSync } from 'node:fs';

const file = process.argv[2] ?? 'dist/index.html';
let html = readFileSync(file, 'utf8');

if (!html.includes('manifest.webmanifest')) {
  const tags = `
    <meta name="theme-color" content="#5B57D6" />
    <meta name="description" content="Léa, votre infirmière de suivi par téléphone." />
    <meta name="mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="default" />
    <meta name="apple-mobile-web-app-title" content="Léa" />
    <link rel="manifest" href="/manifest.webmanifest" />
    <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
    <script>
      if ('serviceWorker' in navigator) {
        window.addEventListener('load', function () {
          navigator.serviceWorker.register('/sw.js').catch(function () {});
        });
      }
    </script>`;

  html = html.replace('</head>', `${tags}</head>`);
}

html = html.replace('<html lang="en">', '<html lang="fr">');
writeFileSync(file, html);
console.log(`PWA tags injected into ${file}`);
