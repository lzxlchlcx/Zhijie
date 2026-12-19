using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Validation;
var validator = new OpenXmlValidator(FileFormatVersions.Office2016);
int num = 0;
foreach(var file in args) {
    using OpenXmlPackage f=file.EndsWith(".pptx")?PresentationDocument.Open(file,false):WordprocessingDocument.Open(file,false);
    var errs=validator.Validate(f).ToList();
    Console.WriteLine(Path.GetFileName(file)+" validation errors: "+errs.Count);
    foreach(var e in errs.Take(10)) Console.WriteLine(e.Description+" | "+e.Part?.Uri+" "+e.Path?.XPath);
    num+=errs.Count;
}
return num>0?1:0;
