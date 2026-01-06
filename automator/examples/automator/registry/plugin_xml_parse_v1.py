import xml.etree.ElementTree as ET

def parse_xml(xml_string):
    root = ET.fromstring(xml_string)
    return root

def main(node, inputs, context):
    xml_string = inputs.get('xml')
    result = parse_xml(xml_string)
    return {'result': ET.tostring(result, encoding='unicode')}
