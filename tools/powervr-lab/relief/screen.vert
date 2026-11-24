#version 450
// SPDX-License-Identifier: MIT
void main()
{
	// Cover the attachment with one triangle, no vertex upload or diagonal seam.
	vec2 p = vec2((gl_VertexIndex << 1) & 2, gl_VertexIndex & 2);
	gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
