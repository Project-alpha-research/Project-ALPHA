import {
  registerLifecycleTests,
  registerWorkstationFeatureTests,
} from './support/workstationHarness'
import {
  registerReferenceTests,
  registerWorkstationTests,
} from './support/workstationSuites'

registerWorkstationTests()
registerWorkstationFeatureTests()
registerReferenceTests()
registerLifecycleTests()
