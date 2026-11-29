import { registerWorkstationFeatureTests } from './support/featureSuites'
import { registerLifecycleTests } from './support/lifecycleSuite'
import {
  registerReferenceTests,
  registerWorkstationTests,
} from './support/workstationSuites'

registerWorkstationTests()
registerWorkstationFeatureTests()
registerReferenceTests()
registerLifecycleTests()
