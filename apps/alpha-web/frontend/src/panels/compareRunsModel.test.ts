import { describe, expect, it } from 'vitest'

import { runIndexNotice, uniqueComparisonMaximum } from './compareRunsModel'

describe('comparison winner semantics', () => {
  it('returns no winner for ties, missing metrics, or a single comparable run', () => {
    expect(uniqueComparisonMaximum([0, 0])).toBeNull()
    expect(uniqueComparisonMaximum([null, null])).toBeNull()
    expect(uniqueComparisonMaximum([0.2, null])).toBeNull()
  })

  it('returns the unique maximum only when two or more runs are comparable', () => {
    expect(uniqueComparisonMaximum([0.1, 0.3, 0.2])).toBe(0.3)
  })
})

describe('run index failure notice', () => {
  it('says the server message in plain words', () => {
    expect(runIndexNotice(new Error('503 Service Unavailable — index is locked [request abc]'))).toBe(
      'Could not load the stored runs. index is locked. Check that the Workstation server is running, then reload the page.',
    )
  })

  it('says the server did not answer for a network failure', () => {
    expect(runIndexNotice(new TypeError('Failed to fetch'))).toBe(
      'Could not load the stored runs. The server did not answer. Check that the Workstation server is running, then reload the page.',
    )
  })
})
