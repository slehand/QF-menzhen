import { clinicRequest } from '@/api/clinic'

export async function request(path, data, method='POST') {
  const response=await clinicRequest(path,data ? {method,body:JSON.stringify(data)} : {})
  const result=await response.json()
  if (result.code && result.code!==200) throw new Error(result.msg || '请求未成功，请刷新后重试')
  return result
}

export const kinds={EQUIPMENT:'设备',ROOM:'场地',STAFF:'人员'}
export const period=r=>r.begins.replace('T',' ').slice(0,16)+' – '+r.ends.slice(11,16)
