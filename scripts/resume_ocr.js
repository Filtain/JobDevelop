// macOS JavaScript for Automation. Recognizes one local resume page with Vision.
ObjC.import('Foundation');
ObjC.import('Vision');
function run(args) {
  const request = $.VNRecognizeTextRequest.alloc.init;
  request.recognitionLevel = 0; // VNRequestTextRecognitionLevelAccurate
  request.recognitionLanguages = $(['zh-Hans','zh-Hant','en-US']);
  request.usesLanguageCorrection = true;
  const url = $.NSURL.fileURLWithPath(args[0]);
  const handler = $.VNImageRequestHandler.alloc.initWithURLOptions(url, $({}));
  const error = Ref();
  if (!handler.performRequestsError($([request]),error)) throw Error('Vision 无法识别此页');
  const lines = [];
  for (let i=0; i<request.results.count; i++) {
    const candidates = request.results.objectAtIndex(i).topCandidates(1);
    if (candidates.count) lines.push(ObjC.unwrap(candidates.firstObject.string));
  }
  return lines.join('\n');
}
