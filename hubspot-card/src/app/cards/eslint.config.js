import { defineConfig, globalIgnores } from 'eslint/config';
import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import react from 'eslint-plugin-react';
import reactHooks from 'eslint-plugin-react-hooks';
import unusedImports from 'eslint-plugin-unused-imports';
import prettier from 'eslint-config-prettier';
import { config as uiExtensionsConfig } from '@hubspot/eslint-config-ui-extensions';

export default defineConfig([
  // Généré par `npm run gen:api` depuis l'OpenAPI du backend : ni relu ni corrigé à la main.
  globalIgnores(['api/openapi.gen.ts']),
  js.configs.recommended,
  tseslint.configs.recommended,
  tseslint.configs.stylistic,
  react.configs.flat.recommended,
  react.configs.flat['jsx-runtime'],
  {
    settings: {
      react: { version: 'detect' },
    },
  },
  ...uiExtensionsConfig,
  reactHooks.configs.flat['recommended-latest'],
  {
    plugins: {
      'unused-imports': unusedImports,
    },
    rules: {
      'react/prop-types': 'off',
      'no-unused-vars': 'off',
      '@typescript-eslint/no-unused-vars': 'off',
      'unused-imports/no-unused-imports': 'error',
      'unused-imports/no-unused-vars': [
        'warn',
        {
          vars: 'all',
          varsIgnorePattern: '^_',
          args: 'after-used',
          argsIgnorePattern: '^_',
        },
      ],
    },
  },
  {
    // Carte de la barre latérale : un aperçu sans action. Elle n'importe ni les fenêtres
    // d'action, ni le phasage, ni les corrections, ni les écritures, ni la carte du milieu et son
    // contexte — son paquet reste léger et le phasage n'est scruté que par la carte d'étude. La
    // lecture partagée (`hooks/useLectureCarte.ts`) lui reste ouverte.
    files: ['resume/**', 'CarteResume.tsx'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: [
                '**/components/generation/**',
                '**/components/phasage/**',
                '**/components/corrections/**',
                '**/components/BandeauIncoherences*',
                '**/hooks/usePhasage*',
                '**/hooks/useGeneration*',
                '**/hooks/useSaisies*',
                '**/hooks/useEcrituresCarte*',
                '**/hooks/useContexteCarte*',
                '**/hooks/useFrais*',
                '**/hooks/useRetribution*',
                '**/contexte/**',
                '**/milieu/**',
              ],
              message:
                'La carte de la barre latérale n’a aucune action : ce module appartient à la carte d’étude.',
            },
          ],
        },
      ],
    },
  },
  {
    // Modules communs à la carte et à l'admin, que l'admin importe par leur chemin : TypeScript
    // pur, sans dépendance — ni React, ni SDK HubSpot, ni module de la carte hors de `commun/`.
    files: ['commun/**'],
    ignores: ['commun/**/*.test.ts'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              regex: '^(?!\\./[^/]+\\.ts$)',
              message:
                'Module commun à la carte et à l’admin : aucun import hors de `commun/`.',
            },
          ],
        },
      ],
    },
  },
  prettier,
]);
