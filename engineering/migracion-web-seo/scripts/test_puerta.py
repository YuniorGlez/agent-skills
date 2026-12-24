"""Pruebas de puerta.py sin red. Uso: python3 -B -m unittest test_puerta (desde scripts/)."""
import datetime
import unittest
import unittest.mock

import puerta


class PuertaTest(unittest.TestCase):
    ahora = datetime.datetime(2026, 12, 24, 12, tzinfo=datetime.timezone.utc)
    ok = {'score': 100, 'scanned_at': '2026-12-24T11:30:00.000Z'}
    bien = {'notas': dict.fromkeys(puerta.CATEGORIAS, 100), 'agentica': []}
    pagina = ('<html><head><title>A</title><meta name="description" content="d">'
              '<link rel="canonical" href="https://a.test/"></head><body><h1>A</h1></body></html>')

    def test_escaneres_exigen_100_reciente(self):
        self.assertEqual(puerta.fallos_de_escaneres(self.ok, {'nota': 100}, self.ahora), [])
        viejo = {**self.ok, 'scanned_at': '2026-12-22T10:00:00.000Z'}
        for agentic, ready in ((viejo, {'nota': 100}), ({'score': 99}, {'nota': 100}), (self.ok, {'error': 'x'})):
            self.assertEqual(len(puerta.fallos_de_escaneres(agentic, ready, self.ahora)), 1)

    def test_cabecera(self):
        url = 'https://a.test/'
        self.assertEqual(puerta.fallos_de_pagina(url, 200, url, self.pagina), [])
        sin = self.pagina.replace('<meta name="description" content="d">', '')
        self.assertEqual(puerta.fallos_de_pagina(url, 200, url, sin), ['falta description en <head>'])
        self.assertEqual(puerta.fallos_de_pagina(url + 'x', 200, url + 'x/', self.pagina), [f'responde 200 en {url}x/'])
        ajena = self.pagina.replace('https://a.test/', 'https://b.test/')
        self.assertEqual(puerta.fallos_de_pagina(url, 200, url, ajena), ['canonical a otra URL: https://b.test/'])

    def test_sitemaps(self):
        ns = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
        archivos = {
            'i': f'<sitemapindex {ns}><sitemap><loc>a</loc></sitemap><sitemap><loc>b</loc></sitemap></sitemapindex>',
            'a': f'<urlset {ns}><url><loc><![CDATA[https://a.test/1]]></loc></url></urlset>',
            'b': f'<urlset {ns}></urlset>'}
        with unittest.mock.patch.object(puerta, 'descargar_bytes', lambda u: (200, u, archivos[u].encode())):
            self.assertEqual(puerta.leer_sitemap('a', set()), ['https://a.test/1'])
            with self.assertRaises(ValueError):
                puerta.leer_sitemap('i', set())

    def test_lighthouse_mediana(self):
        baja = {'notas': {**self.bien['notas'], 'performance': 90}, 'agentica': ['llms-txt']}
        self.assertEqual(puerta.fallos_de_lighthouse([baja, self.bien, self.bien]), [])
        self.assertEqual(puerta.fallos_de_lighthouse([baja, baja, self.bien]),
                         ['performance 90', 'navegación agéntica: llms-txt'])
        self.assertEqual(puerta.fallos_de_lighthouse([None]), ['sin informe de Lighthouse'])


if __name__ == '__main__':
    unittest.main()
