import assert from 'node:assert/strict'
import {fields,derive} from './renderer/js/metrics.js'
import {reduceObservations} from './renderer/js/observations.js'
assert.equal(new Set(fields.map(x=>x[0])).size,167)
let d=reduceObservations({repeat:[[1,1],[2,2],[3,3]],transitions:[[1,2],[1,1]],vesselCSA:[1,5,10,16],plugs:[{lobe:'L',segment:'1'},{lobe:'L',segment:'1'}],spirometry:[3,2.5,2]})
derive(d)
assert.deepEqual([d.ICC,d.Transition12,d.VC5pc,d.VC10pc,d.MPS,d.FEVdecline],[1,50,50,75,1,250])
assert.throws(()=>reduceObservations({tiers:[8]}))
console.log('167 fields, calculations passed')
