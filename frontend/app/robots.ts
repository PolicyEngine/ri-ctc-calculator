import type { MetadataRoute } from 'next';

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: '*',
        allow: '/',
      },
    ],
    sitemap: 'https://policyengine.org/us/rhode-island-ctc-calculator/sitemap.xml',
  };
}
