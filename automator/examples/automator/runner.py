from xml.etree import ElementTree

def plugin_xml_parse(input, context):
    xml = input['xml']
    root = ElementTree.fromstring(xml)
    title = root.find('.//title').text
    return {'title': title}
from automator.errors import PermanentError
import re

def extract_regex(text, pattern):
    match = re.search(pattern, text)
    if match:
        return match.group(0)
    else:
        raise PermanentError("No match found")
import lxml.html

def extract_xml(html, xpath):
    doc = lxml.html.fromstring(html)
    result = doc.xpath(xpath)
    return result[0] if result else ""
import xml.etree.ElementTree as ET

def extract_xml(html, xpath):
    root = ET.fromstring(html)
    result = root.find(xpath)
    return result.text

actions = {
    'extract_xml': extract_xml,
}
