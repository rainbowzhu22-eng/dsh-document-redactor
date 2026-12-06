// Use these functions with the existing Playwright page, not a second browser.
export async function checkSaveFeedback(page) {
  await page.goto(new URL('/host',page.url()).href);
  const middle=page.frames().find(f=>f.url().endsWith('/workbench'));
  const frame=page.frames().find(f=>f.url().endsWith('/document'));
  await frame.waitForFunction(()=>document.documentElement.dataset.redactorDownloadHook==='1');
  await frame.getByRole('link',{name:'另存脱敏文书'}).click();
  const notice=frame.locator('#redactor-native-save');
  await notice.getByText('已保存：sample_脱敏.docx',{exact:true}).waitFor();
  if(await notice.evaluate(e=>getComputedStyle(e).position)!=='static')throw Error('NOTICE_OBSTRUCTS_DOCUMENT');
  await notice.getByRole('button',{name:'打开文件',exact:true}).click();
  await notice.getByText('文件已保存。当前无法打开',{exact:false}).waitFor();
  if((await middle.evaluate(()=>window.failures)).length)throw Error('UNHANDLED_OPEN_ERROR');
  await notice.getByRole('button',{name:'关闭保存提示',exact:true}).click();
  if(await notice.count())throw Error('NOTICE_NOT_CLOSED');
  return {inline:true,friendlyFilename:true,openFailureCaught:true,closeWorks:true};
}
export async function checkConnectionState(page) {
  const origin=new URL(page.url()).origin;
  await page.goto(origin+'/client');
  const status=page.locator('.redactor-header [role=status]');
  await status.getByText('本机运行中',{exact:true}).waitFor({timeout:12000});
  await page.frameLocator('iframe').locator('body').waitFor();
  const framesBefore=page.frames().filter(f=>f.url().endsWith('/document')).length;
  await page.request.post(origin+'/fixture-network',{data:{offline:true}});
  await status.getByText('连接已中断',{exact:true}).waitFor({timeout:12000});
  const alert=await page.locator('.redactor-alert').innerText();
  if(alert.includes('Failed to fetch')||!alert.includes('已有文书与导出文件仍保留'))throw Error('RAW_CONNECTION_ERROR');
  if(page.frames().filter(f=>f.url().endsWith('/document')).length!==framesBefore)throw Error('LOST_DOCUMENT_FRAME');
  await page.request.post(origin+'/fixture-network',{data:{offline:false}});
  await status.getByText('本机运行中',{exact:true}).waitFor({timeout:12000});
  return {disconnectionBadge:true,friendlyRecovery:true,documentPreserved:true,recovered:true};
}
