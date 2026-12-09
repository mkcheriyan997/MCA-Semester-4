// Navigation placeholders. These modules are NOT implemented in F1; they are shown
// disabled and labelled with the execution checkpoint where work is planned to start.
export interface PlannedModule {
  key: string
  label: string
  checkpoint: string
}

export const PLANNED_MODULES: PlannedModule[] = [
  { key: 'access', label: 'Sign-in & permissions', checkpoint: 'F2' },
  { key: 'knowledge', label: 'Knowledge base', checkpoint: 'F3' },
  { key: 'extraction', label: 'Document extraction', checkpoint: 'F4' },
  { key: 'assessment', label: 'HEGEA assessment', checkpoint: 'F5' },
  { key: 'submissions', label: 'Submissions & review', checkpoint: 'F6' },
  { key: 'workflows', label: 'Institutional workflows', checkpoint: 'F8' },
]
