export const DEMO_DIRTY_CSV = `patient_id,age,sex,grade,er_status,pr_status,her2_status,stage,vital_status,os_months
PT001,52,F,G2,pos,pos,neg,IIA,alive,48.3
PT002,67,Male,Grade III,ER+,PR-,HER2-,Stage 3,Dead,12.1
PT003,45,female,well differentiated,Positive,Negative,,IIB,living,36.7
PT004,71,M,3,1,0,0/1+,IV,deceased,8.4
PT005,58,F,moderately differentiated,+,-,Equivocal,Stage II,Alive,52.1
PT006,63,,poorly differentiated,neg,neg,3+,IIIA,dead,15.8
PT007,49,Female,G1,ER-,PR+,HER2+,IA,alive,61.2
PT008,55,f,Intermediate,positive,positive,negative,2B,,42.9
PT009,44,M,Grade 2,Positive,NA,Negative,Stage I,Alive,73.5
PT010,72,Male,High,pos,neg,+,IIIC,Dead,11.3
PT011,61,Female,G3,ER+,PR+,HER2-,IIB,alive,44.7
PT012,38, ,-,Negative,Positive,2+,Stage 2,living,58.1
PT013,66,M,undifferentiated,ER-,PR-,3+,Stage IV,deceased,6.2
PT014,54,Female,Grade I,pos,pos,neg,IA,Alive,89.4
PT015,47,,Low,Positive,Negative,Negative,IIA,alive,67.8
PT016,69,Male,G2,ER+,,HER2-,IIIB,Dead,19.5
PT017,41,F,moderately differentiated,1,1,0,Stage 1,alive,
PT018,75,M,poorly differentiated,Negative,Negative,Positive,IV,dead,4.7
PT019,50,Female,well differentiated,pos,pos,neg,IB,unknown,55.3
PT020,64,Male,Grade 3,ER-,PR-,HER2+,IIIA,Dead,13.9
`

export function createDemoFile(): File {
  const blob = new Blob([DEMO_DIRTY_CSV], { type: 'text/csv' })
  return new File([blob], 'clinical_data_dirty.csv', { type: 'text/csv' })
}
