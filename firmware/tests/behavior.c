/* Host behavioral check of actual firmware source with a deterministic mock driver.
 * This does not validate ESP ABI, target compilation, ISR placement or timing. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "mock_idf.h"
#include "../native_pdm.h"
static i2s_event_callbacks_t callbacks;
static bool enabled, inject_overflow;
static int gpio_levels[48];
static size_t byte_position, read_limit = SIZE_MAX;
esp_err_t gpio_set_level(int p,int value) {gpio_levels[p]=value;return ESP_OK;}
esp_err_t gpio_config(const gpio_config_t *cfg) {(void)cfg;return ESP_OK;}
esp_err_t gpio_set_drive_capability(int pin,int value) {assert(pin==10&&value==3);return ESP_OK;}
int gpio_get_level(int p) {(void)p;return 1;}
void vTaskDelay(int t) {(void)t;}
esp_err_t i2s_new_channel(const i2s_chan_config_t *cfg,void *tx,i2s_chan_handle_t *handle) {
 assert(cfg->id==I2S_NUM_0&&cfg->role==I2S_ROLE_MASTER&&!tx);
 assert(cfg->dma_desc_num==32&&cfg->dma_frame_num==512);
 *handle=(void *)1;byte_position=0;callbacks.on_recv_q_ovf=NULL;return ESP_OK;
}
esp_err_t i2s_channel_init_pdm_rx_mode(i2s_chan_handle_t handle,const i2s_pdm_rx_config_t *cfg) {
 assert(handle&&cfg->clk_cfg.sample_rate_hz==48000&&cfg->clk_cfg.bclk_div==16&&cfg->slot_cfg.slot_mask==255);return ESP_OK;
}
esp_err_t i2s_channel_register_event_callback(i2s_chan_handle_t h,const i2s_event_callbacks_t *c,void *u) {assert(h&&!enabled&&!u);callbacks=*c;assert(callbacks.on_recv_q_ovf);return ESP_OK;}
esp_err_t i2s_channel_enable(i2s_chan_handle_t h) {assert(h&&callbacks.on_recv_q_ovf);enabled=true;return ESP_OK;}
esp_err_t i2s_channel_disable(i2s_chan_handle_t h) {assert(h);enabled=false;return ESP_OK;}
esp_err_t i2s_del_channel(i2s_chan_handle_t h) {assert(h&&!enabled);return ESP_OK;}
static void overflow(void) {i2s_event_data_t event={.size=2048};assert(!callbacks.on_recv_q_ovf((void *)1,&event,NULL));}
esp_err_t i2s_channel_read(i2s_chan_handle_t h,void *dest,size_t request,size_t *got,uint32_t timeout) {
 assert(h&&enabled&&timeout==1000);*got=request<read_limit?request:read_limit;
 for(size_t i=0;i<*got;++i){size_t index=byte_position+i;int16_t value=(int16_t)(1000+(index/16)*10+(index/2)%8);((uint8_t *)dest)[i]=((uint8_t *)&value)[index%2];}
 byte_position+=*got;if(inject_overflow){inject_overflow=false;overflow();}return *got==request?ESP_OK:ESP_ERR_TIMEOUT;
}
#include "../native_pdm.c"
int main(void) {
 const uint8_t order[8]={7,6,5,4,3,2,1,0};int16_t out[32];size_t frames;
 for(unsigned mask=1;mask<=255;++mask){
  assert(native_pdm_start(mask,order,true)==ESP_OK);byte_position=0;
  unsigned channels=__builtin_popcount(mask);assert(native_pdm_read(out,channels*2,&frames)==ESP_OK&&frames==2);
  size_t dst=0;for(unsigned f=0;f<2;++f)for(unsigned p=0;p<8;++p)if(mask&(1U<<p))assert(out[dst++]==(int16_t)(1000+10*f+order[p]));
  assert(native_pdm_stop()==ESP_OK);
 }
 assert(native_pdm_start(1,order,true)==ESP_OK);byte_position=0;
 read_limit=5;assert(native_pdm_read(out,2,&frames)==ESP_ERR_TIMEOUT&&frames==0);
 read_limit=9;assert(native_pdm_read(out,2,&frames)==ESP_ERR_TIMEOUT&&frames==0);
 read_limit=3;assert(native_pdm_read(out,2,&frames)==ESP_OK&&frames==1&&out[0]==1007);
 read_limit=SIZE_MAX;assert(native_pdm_read(out,1,&frames)==ESP_OK&&frames==1&&out[0]==1017);assert(native_pdm_stop()==ESP_OK);
 /* Queue overflow during startup, before a read, within a read, and at shutdown. */
 inject_overflow=true;assert(native_pdm_start(255,order,true)==NATIVE_PDM_ERR_DROPPED_FRAME);assert(!enabled&&gpio_levels[21]==0&&gpio_levels[12]==1);
 assert(native_pdm_start(255,order,true)==ESP_OK);overflow();frames=123;assert(native_pdm_read(out,8,&frames)==NATIVE_PDM_ERR_DROPPED_FRAME&&frames==0&&!enabled);
 assert(native_pdm_start(255,order,true)==ESP_OK);inject_overflow=true;frames=123;assert(native_pdm_read(out,8,&frames)==NATIVE_PDM_ERR_DROPPED_FRAME&&frames==0&&!enabled);
 assert(native_pdm_start(255,order,true)==ESP_OK);overflow();assert(native_pdm_stop()==NATIVE_PDM_ERR_DROPPED_FRAME);
 assert(native_pdm_start(0,order,true)==ESP_ERR_INVALID_ARG);assert(native_pdm_start(1,order,false)==ESP_ERR_INVALID_ARG);
 const uint8_t bad[8]={0,0,2,3,4,5,6,7};assert(native_pdm_start(1,bad,true)==ESP_ERR_INVALID_ARG);
 puts("PASS: 255 population masks, frame order, partial reads, startup/read/stop overflow latch, cleanup and invalid configuration");
}
