import fs from 'node:fs/promises'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const workspaceDir = '/Users/vishwaraj/AgroTech Ai'
const skillDir = '/Users/vishwaraj/.codex/plugins/cache/openai-primary-runtime/presentations/26.1209.12334/skills/Presentations'
const runtimePython = '/Users/vishwaraj/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3'
const candidatePath = path.join(workspaceDir, '.presentation-build/AgroTech_AI_EDI_Project_Presentation.candidate.pptx')
const finalPath = path.join(workspaceDir, 'output/AgroTech_AI_EDI_Project_Presentation_Final.pptx')
const { finalizePresentation } = await import(pathToFileURL(path.join(skillDir, 'container_tools/artifact_tool_utils.mjs')).href)
const result = await finalizePresentation({
  workspaceDir,
  candidatePath,
  finalPath,
  pythonExecutable: runtimePython,
  integrityValidatorPath: path.join(skillDir, 'container_tools/inspect_presentation_package_integrity.py'),
  layoutValidatorPath: path.join(skillDir, 'container_tools/inspect_presentation_layout_geometry.py'),
  layoutArgs: ['--expected-slide-size-emu', '12192000,6858000', '--cover-role', 'cover'],
  explicitTotalSlideCount: 10,
  requiredNativeTableOwnerSlides: [],
  requiredNativeChartOwnerSlides: [],
  fontPolicy: { basis: 'design', families: ['Arial'] },
  verifyArtifactToolImport: true,
  receiptPath: path.join(workspaceDir, '.presentation-build/AgroTech_AI_EDI_Project_Presentation_Final.validation.json'),
})
console.log(JSON.stringify(result, null, 2))
