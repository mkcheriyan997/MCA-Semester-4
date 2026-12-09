import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'test-results', 'playwright-report'] },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, globals: { ...globals.browser, ...globals.node } },
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // Output encoding (FR-SEC-01): never inject raw HTML; React escapes text by default.
      'no-restricted-syntax': [
        'error',
        { selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']", message: 'Raw HTML injection is forbidden.' },
        { selector: "MemberExpression[property.name=/^(innerHTML|outerHTML)$/]", message: 'Raw HTML injection is forbidden.' },
        { selector: "CallExpression[callee.property.name='insertAdjacentHTML']", message: 'Raw HTML injection is forbidden.' },
        { selector: "CallExpression[callee.object.name='document'][callee.property.name='write']", message: 'document.write is forbidden.' },
      ],
      'no-restricted-properties': [
        'error',
        { object: 'localStorage', message: 'Do not store data in localStorage (credentials stay in HttpOnly cookies).' },
        { object: 'sessionStorage', message: 'Do not store data in sessionStorage.' },
      ],
      'no-eval': 'error',
      'no-implied-eval': 'error',
    },
  },
)
