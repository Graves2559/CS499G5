export async function createOutputPdf(text: string, name: string): Promise<File> {
  const [{ default: pdfMake }, { default: fonts }] = await Promise.all([
    import("pdfmake/build/pdfmake"),
    import("pdfmake/build/vfs_fonts"),
  ]);
  pdfMake.addVirtualFileSystem(fonts);

  const blob = await pdfMake.createPdf({
    info: { title: name.replace(/\.pdf$/i, "") },
    pageSize: "A4",
    pageMargins: [48, 48, 48, 48],
    defaultStyle: { font: "Roboto", fontSize: 11, lineHeight: 1.3 },
    content: [{ text: text.replace(/\r\n?/g, "\n").replace(/\t/g, "    "), preserveLeadingSpaces: true }],
    footer: (page, total) => ({ text: `${page} / ${total}`, alignment: "center", fontSize: 9, color: "#666666", margin: [0, 12, 0, 0] }),
  }).getBlob();

  return new File([blob], name, { type: "application/pdf" });
}
