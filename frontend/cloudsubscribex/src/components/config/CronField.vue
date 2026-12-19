<template>
  <div class="cron-field">
    <select v-model="mode" class="field cron-mode">
      <option value="daily">每天</option>
      <option value="hourly">每小时</option>
      <option value="weekly">每周</option>
      <option value="custom">自定义表达式</option>
    </select>
    <template v-if="mode==='daily'||mode==='weekly'">
      <select v-if="mode==='weekly'" v-model.number="weekday" class="field cron-sel">
        <option v-for="(d,i) in days" :key="i" :value="i">周{{ d }}</option>
      </select>
      <input v-model="times" class="field cron-times" placeholder="13:00,23:00" title="多个时间用逗号分隔">
    </template>
    <select v-else-if="mode==='hourly'" v-model.number="minute" class="field cron-sel">
      <option v-for="m in [0,5,10,15,20,30,45]" :key="m" :value="m">第 {{ m }} 分钟</option>
    </select>
    <input v-else v-model="custom" class="field mono cron-times" placeholder="0 13,23 * * *">
  </div>
</template>
<script setup>
import { ref, watch } from "vue"
const props = defineProps({ modelValue: { type: String, default: "" } })
const emit = defineEmits(["update:modelValue"])
const days = ["日","一","二","三","四","五","六"]
const mode = ref("custom"), times = ref("13:00,23:00"), weekday = ref(1), minute = ref(0), custom = ref(props.modelValue || "")
function parse(v){
  const p = (v||"").trim().split(/\s+/)
  if (p.length===5){
    const [mi,h,dom,mon,dow]=p
    if (dom==="*"&&mon==="*"&&dow==="*"&&/^\d+$/.test(mi)&&/^[\d,]+$/.test(h)){ mode.value="daily"; times.value=h.split(",").map(x=>`${x.padStart(2,"0")}:${mi.padStart(2,"0")}`).join(","); return }
    if (h==="*"&&dom==="*"&&mon==="*"&&dow==="*"&&/^\d+$/.test(mi)){ mode.value="hourly"; minute.value=+mi; return }
    if (dom==="*"&&mon==="*"&&/^\d+$/.test(dow)&&/^\d+$/.test(mi)&&/^\d+$/.test(h)){ mode.value="weekly"; weekday.value=+dow; times.value=`${h.padStart(2,"0")}:${mi.padStart(2,"0")}`; return }
  }
  mode.value="custom"; custom.value=v||""
}
parse(props.modelValue)
function build(){
  if (mode.value==="custom") return custom.value
  if (mode.value==="hourly") return `${minute.value} * * * *`
  const list = times.value.split(/[,，\s]+/).filter(Boolean).map(t=>t.split(":").map(Number)).filter(([h,m])=>h>=0&&h<24&&m>=0&&m<60)
  if (!list.length) return props.modelValue
  const mins=[...new Set(list.map(x=>x[1]))], hours=[...new Set(list.map(x=>x[0]))]
  const dow = mode.value==="weekly"?weekday.value:"*"
  return `${mins.join(",")} ${hours.join(",")} * * ${dow}`
}
watch([mode,times,weekday,minute,custom],()=>{ const v=build(); if(v!==props.modelValue) emit("update:modelValue",v) })
watch(()=>props.modelValue,v=>{ if(v!==build()) parse(v) })
</script>
<style scoped>
.cron-field{display:flex;gap:8px;width:100%}
.cron-mode{flex:0 0 108px}.cron-sel{flex:0 0 120px}.cron-times{flex:1;min-width:0}
</style>
