<template>
  <div class="tab-save-bar d-flex align-center ga-2 mt-4">
    <v-chip v-if="dirty" size="small" variant="tonal" color="warning" prepend-icon="mdi-alert-circle-outline">
      有未保存修改
    </v-chip>
    <v-chip v-else size="small" variant="tonal" color="success" prepend-icon="mdi-check-circle-outline">
      已同步
    </v-chip>
    <v-spacer />
    <v-btn
      color="primary"
      variant="flat"
      size="small"
      prepend-icon="mdi-content-save-check-outline"
      :loading="saving"
      :disabled="!dirty"
      @click="emit('save')">
      保存本页配置
    </v-btn>
  </div>
</template>

<script setup>
const props = defineProps({
  dirty: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(["save"])
</script>
